#!/usr/bin/env python3
# ---
# title: secretive_repro
# description: Secretive 에이전트의 short read("communication with agent failed")를 재현하고 수신 측 재조립으로 사라지는지 확인하는 스크립트
# authors: [coralstay]
# license: AGPL-3.0-only
# status: draft
# task: TASK-1
# created_date: '2026-11-06'
# updated_date: '2026-11-06'
# ---
# [왜] Secretive SSH 에이전트로 커밋 서명 · 접속이 가끔 'communication with agent failed' 로 실패했다(2026-11, upkeep DRAFT-17).
#   원인(에이전트가 소켓 읽기 한 번을 메시지 하나로 보는 short read)을 재현하고, 받는 쪽에서 프레임을 모으면 사라지는지 보여 줘야 했다.
# [동작] 입력: Secretive 공개 키 · 횟수 · 지연 옵션 → 처리: 실제 ssh-keygen · Secretive 로 ① 직접 ② 길이 4바이트와 본문을 나눠 보내는 중계 ③ 나눔 중계 +
#   프레임을 모아 보내는 C 중계(실행 때 cc 로 컴파일) ④ 동시 서명 부하 ⑤ git commit -S ⑥ OpenSSH ssh-agent 대조군을 차례로 돌림 → 출력: 경우별 성공 · 실패 수
# [확인] 자동 테스트는 없다. 재현 결과와 해석은 troubleshooting-1.md(§3 실험 · §4 원인과 증거)에 있다. 2026-11-29 건강 점검에서 python 문법만 다시
#   확인했다.
# [한계] macOS · Xcode 명령줄 도구 · Secretive 키가 있어야 하고, 서명 요청마다 실제 Secretive 서명(알림 · 인증)이 일어난다. C 중계는 기법을 보여 주는 테스트
#   도구이지 Secretive 수정이 아니다. 업스트림(#577) 게시는 아직 안 했다(DRAFT-1).
"""Reproduce "communication with agent failed" from Secretive, and check that
receiver-side reassembly removes it.

All steps use the real ssh-keygen and a real Secretive key:
  1. direct             ssh-keygen -> Secretive
  2. split              ssh-keygen -> relay that sends each frame's 4-byte length
                        and its body as two writes with a gap -> Secretive
  3. split + reassemble ssh-keygen -> same split relay -> C relay that accumulates
                        bytes and forwards only complete frames, one write each
                        -> Secretive
  4. load               N concurrent signs, direct vs through the reassembly relay
  5. git commit -S      through the split relay, with and without reassembly
  6. control            ssh-keygen -> split relay -> OpenSSH's own ssh-agent

The C reassembly relay is embedded below and compiled with `cc` at run time.
It is a test harness that illustrates the technique, not a patch for Secretive.

Requirements: macOS, Python 3.8+, Xcode command line tools (cc, git, ssh-keygen),
and a Secretive key. Every sign request is one Secretive signature: a notify-only
key posts one notification per request, and a key that requires authentication
prompts every time, so use a notify-only key.

Usage:
    python3 secretive_repro.py <path to the Secretive key's .pub>
            [--delay 0.05] [--runs 5] [--concurrency 16] [--rounds 3]
"""
import argparse
import concurrent.futures
import os
import platform
import socket
import struct
import subprocess
import sys
import tempfile
import threading
import time

DEFAULT_AGENT = os.path.expanduser(
    "~/Library/Containers/com.maxgoedjen.Secretive.SecretAgent/Data/socket.ssh"
)

REASSEMBLE_C = r"""
#include <arpa/inet.h>
#include <errno.h>
#include <pthread.h>
#include <signal.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/socket.h>
#include <sys/un.h>
#include <unistd.h>

#define MAX_LEN (256 * 1024)            /* same cap as OpenSSH AGENT_MAX_LEN */
static const char *agent_path;

static int write_all(int fd, const unsigned char *b, size_t n)
{
    while (n > 0) {
        ssize_t w = write(fd, b, n);
        if (w < 0) { if (errno == EINTR) continue; return -1; }
        b += w; n -= (size_t)w;
    }
    return 0;
}

struct pair { int client, agent; };

static void *agent_to_client(void *p)   /* replies are copied unchanged */
{
    struct pair *x = p;
    unsigned char buf[65536];
    ssize_t r;
    while ((r = read(x->agent, buf, sizeof(buf))) > 0)
        if (write_all(x->client, buf, (size_t)r) < 0) break;
    shutdown(x->client, SHUT_WR);
    return NULL;
}

/* accumulate / extract / keep the remainder; each complete frame -> one write */
static void client_to_agent(int fd, int agent)
{
    static __thread unsigned char acc[4 + MAX_LEN];
    size_t used = 0;
    for (;;) {
        ssize_t r = read(fd, acc + used, sizeof(acc) - used);   /* 1) append */
        if (r == 0) return;
        if (r < 0) { if (errno == EINTR) continue; return; }
        used += (size_t)r;
        size_t off = 0;
        while (used - off >= 4) {                               /* 2) extract */
            uint32_t len;
            memcpy(&len, acc + off, 4);
            len = ntohl(len);
            if (len > MAX_LEN) return;                          /*    cap */
            if (used - off < 4 + (size_t)len) break;            /*    incomplete */
            if (write_all(agent, acc + off, 4 + len) < 0) return;
            off += 4 + len;
        }
        memmove(acc, acc + off, used - off);                    /* 3) keep remainder */
        used -= off;
    }
}

static void *serve(void *p)
{
    int client = (int)(intptr_t)p;
    struct sockaddr_un a;
    memset(&a, 0, sizeof(a));
    a.sun_family = AF_UNIX;
    strncpy(a.sun_path, agent_path, sizeof(a.sun_path) - 1);
    int agent = socket(AF_UNIX, SOCK_STREAM, 0);
    if (agent < 0 || connect(agent, (struct sockaddr *)&a, sizeof(a)) < 0) { close(client); return NULL; }
    struct pair x = { client, agent };
    pthread_t t;
    pthread_create(&t, NULL, agent_to_client, &x);
    client_to_agent(client, agent);
    shutdown(agent, SHUT_WR);
    pthread_join(t, NULL);
    close(agent);
    close(client);
    return NULL;
}

int main(int argc, char *argv[])
{
    if (argc != 3) { fprintf(stderr, "usage: %s <listen> <agent>\n", argv[0]); return 2; }
    signal(SIGPIPE, SIG_IGN);
    agent_path = argv[2];
    struct sockaddr_un l;
    memset(&l, 0, sizeof(l));
    l.sun_family = AF_UNIX;
    strncpy(l.sun_path, argv[1], sizeof(l.sun_path) - 1);
    unlink(argv[1]);
    int s = socket(AF_UNIX, SOCK_STREAM, 0);
    if (s < 0 || bind(s, (struct sockaddr *)&l, sizeof(l)) < 0 || listen(s, 64) < 0) { perror("listen"); return 1; }
    for (;;) {
        int c = accept(s, NULL, NULL);
        if (c < 0) { if (errno == EINTR) continue; perror("accept"); return 1; }
        pthread_t t;
        pthread_create(&t, NULL, serve, (void *)(intptr_t)c);
        pthread_detach(t);
    }
}
"""


# --------------------------------------------------------------- split relay
def recv_exact(sock, n):
    buf = b""
    while len(buf) < n:
        chunk = sock.recv(n - len(buf))
        if not chunk:
            return None
        buf += chunk
    return buf


def shutdown(*socks):
    for s in socks:
        try:
            s.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass


def split_client_to_agent(client, agent, delay):
    """Forward whole frames, writing the length and the body separately."""
    try:
        while True:
            header = recv_exact(client, 4)
            if header is None:
                break
            body = recv_exact(client, struct.unpack(">I", header)[0])
            if body is None:
                break
            agent.sendall(header)  # ---- 1
            time.sleep(delay)
            agent.sendall(body)  # ---- 2
    except OSError:
        pass
    finally:
        shutdown(client, agent)


def copy_agent_to_client(agent, client):
    try:
        while True:
            data = agent.recv(65536)
            if not data:
                break
            client.sendall(data)
    except OSError:
        pass
    finally:
        shutdown(client)


def start_split_relay(listen_path, agent_path, delay):
    server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    server.bind(listen_path)
    server.listen(64)

    def serve():
        while True:
            client, _ = server.accept()
            agent = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            agent.connect(agent_path)
            threading.Thread(target=split_client_to_agent, args=(client, agent, delay), daemon=True).start()
            threading.Thread(target=copy_agent_to_client, args=(agent, client), daemon=True).start()

    threading.Thread(target=serve, daemon=True).start()
    return listen_path


# ------------------------------------------------------------------ helpers
def wait_for_socket(path, timeout=5.0):
    end = time.time() + timeout
    while time.time() < end:
        if os.path.exists(path):
            return True
        time.sleep(0.05)
    return False


def sign_once(sock_path, pubkey, workdir, n):
    msg = os.path.join(workdir, f"msg{n}")
    with open(msg, "w") as f:
        f.write("test\n")
    p = subprocess.run(
        ["ssh-keygen", "-Y", "sign", "-n", "file", "-f", pubkey, msg],
        env=dict(os.environ, SSH_AUTH_SOCK=sock_path),
        capture_output=True, text=True,
    )
    err = ""
    if p.returncode != 0:
        lines = [l for l in p.stderr.splitlines() if "agent" in l or "key" in l] or p.stderr.splitlines()
        err = lines[0] if lines else f"exit {p.returncode}"
    return p.returncode == 0, err


def report(label, result, detail=""):
    print(f"  {label:<24} {result:<11} {detail}")


def sequential(label, sock_path, pubkey, workdir, runs):
    ok, last = 0, ""
    for n in range(runs):
        good, err = sign_once(sock_path, pubkey, workdir, n)
        ok += good
        last = err or last
    report(label, f"{ok}/{runs} ok", last)


def concurrent_signs(label, sock_path, pubkey, workdir, width, rounds):
    total = failed = 0
    with concurrent.futures.ThreadPoolExecutor(max_workers=width) as pool:
        for r in range(rounds):
            results = list(pool.map(lambda i: sign_once(sock_path, pubkey, workdir, 1000 + r * width + i),
                                    range(width)))
            total += len(results)
            failed += sum(1 for good, _ in results if not good)
    report(label, f"{total - failed}/{total} ok")


def git_commit(label, sock_path, pubkey, workdir):
    repo = os.path.join(workdir, "repo")
    if not os.path.isdir(repo):
        subprocess.run(["git", "init", "-q", repo], check=True)
    p = subprocess.run(
        ["git", "-C", repo, "-c", "user.name=t", "-c", "user.email=t@example.com",
         "-c", "gpg.format=ssh", "-c", f"user.signingkey={pubkey}",
         "commit", "-q", "-S", "--allow-empty", "-m", "test"],
        env=dict(os.environ, SSH_AUTH_SOCK=sock_path),
        capture_output=True, text=True,
    )
    detail = " / ".join(l for l in p.stderr.splitlines() if "agent" in l or "fatal" in l)
    report(label, f"exit {p.returncode}", detail)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("pubkey", help="public key of a Secretive key (.pub)")
    ap.add_argument("--agent", default=DEFAULT_AGENT, help="Secretive agent socket")
    ap.add_argument("--delay", type=float, default=0.05, help="gap between length and body, seconds")
    ap.add_argument("--runs", type=int, default=5)
    ap.add_argument("--concurrency", type=int, default=16)
    ap.add_argument("--rounds", type=int, default=3)
    args = ap.parse_args()
    pubkey = os.path.abspath(os.path.expanduser(args.pubkey))

    ssh_version = subprocess.run(["ssh", "-V"], capture_output=True, text=True).stderr.strip()
    print(f"ssh: {ssh_version}")
    print(f"macOS: {platform.mac_ver()[0]} {platform.machine()}")
    print(f"gap: {args.delay}s")

    procs = []
    with tempfile.TemporaryDirectory(prefix="sr-", dir="/tmp") as tmp:  # ---- 3
        try:
            relay_bin = os.path.join(tmp, "reassemble")
            src = os.path.join(tmp, "reassemble.c")
            with open(src, "w") as f:
                f.write(REASSEMBLE_C)
            subprocess.run(["cc", "-O2", "-o", relay_bin, src], check=True)  # ---- 4

            fix = os.path.join(tmp, "fix.sock")
            procs.append(subprocess.Popen([relay_bin, fix, args.agent]))
            if not wait_for_socket(fix):
                sys.exit("reassembly relay did not start")
            split_direct = start_split_relay(os.path.join(tmp, "split.sock"), args.agent, args.delay)
            split_fixed = start_split_relay(os.path.join(tmp, "split-fix.sock"), fix, args.delay)

            print("\nsequential signs")
            sequential("direct", args.agent, pubkey, tmp, args.runs)
            sequential("split", split_direct, pubkey, tmp, args.runs)  # ---- 5
            sequential("split + reassemble", split_fixed, pubkey, tmp, args.runs)  # ---- 6

            print(f"\nload: {args.concurrency} concurrent signs x {args.rounds} rounds, no artificial gap")
            concurrent_signs("direct", args.agent, pubkey, tmp, args.concurrency, args.rounds)
            concurrent_signs("reassemble", fix, pubkey, tmp, args.concurrency, args.rounds)

            print("\ngit commit -S")
            git_commit("split", split_direct, pubkey, tmp)
            git_commit("split + reassemble", split_fixed, pubkey, tmp)

            print("\ncontrol: OpenSSH ssh-agent, throwaway ed25519 key")
            agent_sock = os.path.join(tmp, "ssh-agent.sock")
            procs.append(subprocess.Popen(["ssh-agent", "-D", "-a", agent_sock],
                                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL))
            if not wait_for_socket(agent_sock):
                sys.exit("ssh-agent did not start")
            key = os.path.join(tmp, "control_key")
            subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", key], check=True)
            subprocess.run(["ssh-add", "-q", key], env=dict(os.environ, SSH_AUTH_SOCK=agent_sock), check=True)
            split_ssh_agent = start_split_relay(os.path.join(tmp, "split-agent.sock"), agent_sock, args.delay)
            sequential("split -> ssh-agent", split_ssh_agent, key + ".pub", tmp, args.runs)  # ---- 7
        finally:
            for p in procs:
                p.terminate()
                p.wait()


if __name__ == "__main__":
    main()


# ======== 노트 ========
# 1 길이 4바이트를 먼저 따로 쓴다
#   설명: 프레임의 길이(4바이트)만 먼저 sendall하고 delay만큼 쉰다. OpenSSH ssh-keygen이 요청을 length, body 두 번의 write로 보내는 것을 그대로 흉내 내며,
#   받는 쪽 read가 길이만 읽고 돌아오게 만드는 것이 short read 재현의 방아쇠다.
#   관련: troubleshooting-1.md, framing_demo.c
#   개념: short read, 프레임(길이 접두 메시지)
# 2 본문은 간격 뒤에 따로 쓴다
#   설명: 1의 gap 뒤에 body를 별도 write로 보낸다. 릴레이는 클라이언트에서 프레임 전체를 먼저 받은 뒤(recv_exact) 쪼개 쓰므로 어떤 클라이언트로도 같은 분할이 나온다.
# 3 소켓 경로를 /tmp 아래 짧게 둔다
#   설명: 임시 디렉터리를 일부러 /tmp 아래 짧은 접두사(sr-)로 만든다. macOS에서 AF_UNIX의 sun_path는 104바이트로 제한되어, 긴 기본 임시 경로에서는 bind가 실패하기 때문이다.
#   개념: sun_path 길이 제한
# 4 재조립 릴레이를 실행 시점에 cc로 컴파일한다
#   설명: REASSEMBLE_C 문자열(누적 -> 완성된 프레임만 한 번에 write -> 나머지 보존, 길이 상한 256KiB)을 임시 디렉터리에 쓰고 컴파일한다.
#   문자열 안의 C 코드에는 줄 끝 표식을 달 수 없어(문자열 내용이 바뀐다) 같은 로직의 표식은 framing_demo.c의 fixed_serve(4~8)에 있다.
#   설명: 수신 측 재조립이 결함을 없앤다는 주장의 근거이며, Secretive 패치가 아니라 기법을 보이는 테스트 하네스다.
#   관련: framing_demo.c
# 5 분할 릴레이 직결: 실패가 기대 결과
#   설명: ssh-keygen -> 분할 릴레이 -> Secretive. 이 줄이 재현의 핵심 단언이며, Secretive의 short read 결함 때문에 "communication with agent failed"로 실패하는 것이 기대 결과다(문서 기준 매번 재현).
#   관련: troubleshooting-1.md
# 6 분할 + 재조립: 성공이 기대 결과
#   설명: 같은 분할 릴레이 뒤에 재조립 릴레이를 두면 모든 서명이 성공해야 한다. 5와 6의 대비가 원인이 수신 측 프레이밍이라는 증거다.
# 7 대조군: OpenSSH ssh-agent
#   설명: 일회용 ed25519 키를 넣은 OpenSSH ssh-agent 앞에 같은 분할 릴레이를 두어 성공해야 한다. 분할 자체는 정상 에이전트가 견디는 입력임을 보여 주어, 실패가 릴레이가 아니라 Secretive의 결함임을 가른다.
