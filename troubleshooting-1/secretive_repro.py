#!/usr/bin/env python3
# ---
# title: secretive_repro
# description: Secretive 에이전트의 short read("communication with agent failed")를 재현하고 수신 측 재조립으로 사라지는지 확인하는 스크립트
# authors: [coralstay, ai-antigravity]
# license: AGPL-3.0-only
# status: draft
# task: TASK-1
# created_date: '2026-11-06'
# updated_date: '2026-12-23'
# ---
# [왜] Secretive SSH 에이전트로 커밋 서명·접속 시 발생하는 'communication with agent failed'의 원인(short read)을 재현하고 수신 측 재조립으로 해소됨을 증명하며,
#   .sig 충돌·대화형 행·소켓 FD 누수·O(N^2) 수신·SHUT_RDWR 조기 절단 결함을 제거해야 한다.
# [동작] FramingRelay 컨텍스트 매니저, IsolatedStepWorkdir, SigningExperimentRunner 및 공유 C 중계(reassemble_relay.c + ssh_agent_framer.c)로
#   직접·분할·분할+재조립·동시 서명·git commit -S·OpenSSH ssh-agent 대조군을 멱등·결정론적으로 실행한다.
# [확인] tests/test_troubleshooting_1.py가 OpenSSH ssh-agent 기반 다단계 멱등성·4-way 차분·메타모픽 분할·FD 누수·ASan/UBSan/TSan으로 검증한다.
# [한계] 실제 Secretive Touch ID 서명은 macOS 실기 전용이며, 오프라인 자동 테스트는 로컬 OpenSSH ssh-agent와 모의 에코 서버로 프레이밍 계약을 검증한다.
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

Usage:
    python3 secretive_repro.py <path to the Secretive key's .pub>
            [--delay 0.05] [--runs 5] [--concurrency 16] [--rounds 3]
"""

from __future__ import annotations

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
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from typing import Self

DEFAULT_AGENT = os.path.expanduser(
    "~/Library/Containers/com.maxgoedjen.Secretive.SecretAgent/Data/socket.ssh"
)
MAX_FRAME_LENGTH = 256 * 1024
SUN_PATH_LIMIT = 104
SIGN_TIMEOUT_SECONDS = 30.0
PROCESS_STOP_TIMEOUT_SECONDS = 5.0
SCRIPT_DIR = Path(__file__).resolve().parent


def validate_unix_socket_path(socket_path: str) -> None:
    encoded_path = socket_path.encode("utf-8")
    if not encoded_path or len(encoded_path) >= SUN_PATH_LIMIT:
        raise ValueError(
            f"AF_UNIX socket path must be 1..{SUN_PATH_LIMIT - 1} bytes, got {len(encoded_path)}: {socket_path}"
        )


def recv_exact(sock: socket.socket, expected_bytes: int) -> bytes | None:
    """Receive exactly expected_bytes in O(N) using preallocated bytearray + memoryview."""
    if expected_bytes < 0 or expected_bytes > MAX_FRAME_LENGTH:
        return None
    if expected_bytes == 0:
        return b""
    buffer = bytearray(expected_bytes)
    view = memoryview(buffer)
    bytes_received = 0
    while bytes_received < expected_bytes:
        chunk_size = sock.recv_into(view[bytes_received:])
        if chunk_size == 0:
            return None
        bytes_received += chunk_size
    return bytes(buffer)


def shutdown_write_quietly(sock: socket.socket) -> None:
    try:
        sock.shutdown(socket.SHUT_WR)
    except OSError:
        pass


def close_quietly(sock: socket.socket) -> None:
    try:
        sock.close()
    except OSError:
        pass


def split_client_to_agent(
    client_socket: socket.socket,
    agent_socket: socket.socket,
    delay_seconds: float,
) -> None:
    """Forward complete frames while splitting the 4-byte length header and body."""
    try:
        while True:
            header = recv_exact(client_socket, 4)
            if header is None:
                break
            payload_length = struct.unpack(">I", header)[0]
            if payload_length > MAX_FRAME_LENGTH:
                break
            body = recv_exact(client_socket, payload_length)
            if body is None:
                break
            agent_socket.sendall(header)  # ---- 1
            if delay_seconds > 0.0:
                time.sleep(delay_seconds)
            if body:
                agent_socket.sendall(body)  # ---- 2
    except OSError:
        pass
    finally:
        shutdown_write_quietly(agent_socket)


def copy_agent_to_client(
    agent_socket: socket.socket,
    client_socket: socket.socket,
) -> None:
    """Forward agent responses unchanged and signal half-close on EOF."""
    try:
        while True:
            reply_chunk = agent_socket.recv(65536)
            if not reply_chunk:
                break
            client_socket.sendall(reply_chunk)
    except OSError:
        pass
    finally:
        shutdown_write_quietly(client_socket)


class FramingRelay:
    """Context manager running an AF_UNIX relay that splits each frame into length + body."""

    def __init__(self, listen_path: str, agent_path: str, delay_seconds: float) -> None:
        validate_unix_socket_path(listen_path)
        validate_unix_socket_path(agent_path)
        if delay_seconds < 0.0:
            raise ValueError(f"delay_seconds must be >= 0, got {delay_seconds}")
        self.listen_path = listen_path
        self.agent_path = agent_path
        self.delay_seconds = delay_seconds
        self._stop_event = threading.Event()
        self._server_socket: socket.socket | None = None
        self._accept_thread: threading.Thread | None = None
        self._worker_threads: list[threading.Thread] = []
        self._lock = threading.Lock()

    def start(self) -> str:
        if os.path.exists(self.listen_path):
            os.unlink(self.listen_path)
        server_socket = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        server_socket.bind(self.listen_path)
        server_socket.listen(64)
        server_socket.settimeout(0.2)
        self._server_socket = server_socket
        self._accept_thread = threading.Thread(target=self._accept_loop, daemon=True)
        self._accept_thread.start()
        return self.listen_path

    def _accept_loop(self) -> None:
        assert self._server_socket is not None
        while not self._stop_event.is_set():
            try:
                client_socket, _ = self._server_socket.accept()
            except TimeoutError:
                continue
            except OSError:
                break
            connection_thread = threading.Thread(
                target=self._handle_connection,
                args=(client_socket,),
                daemon=True,
            )
            with self._lock:
                self._worker_threads = [thread for thread in self._worker_threads if thread.is_alive()]
                self._worker_threads.append(connection_thread)
            connection_thread.start()

    def _handle_connection(self, client_socket: socket.socket) -> None:
        agent_socket = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        try:
            agent_socket.connect(self.agent_path)
        except OSError:
            close_quietly(agent_socket)
            close_quietly(client_socket)
            return

        reply_thread = threading.Thread(
            target=copy_agent_to_client,
            args=(agent_socket, client_socket),
            daemon=True,
        )
        reply_thread.start()
        try:
            split_client_to_agent(client_socket, agent_socket, self.delay_seconds)
            reply_thread.join(timeout=PROCESS_STOP_TIMEOUT_SECONDS)
        finally:
            close_quietly(agent_socket)
            close_quietly(client_socket)

    def close(self) -> None:
        self._stop_event.set()
        if self._server_socket is not None:
            close_quietly(self._server_socket)
            self._server_socket = None
        if self._accept_thread is not None:
            self._accept_thread.join(timeout=2.0)
            self._accept_thread = None
        with self._lock:
            active_workers = list(self._worker_threads)
            self._worker_threads.clear()
        for worker in active_workers:
            worker.join(timeout=2.0)
        if os.path.exists(self.listen_path):
            try:
                os.unlink(self.listen_path)
            except OSError:
                pass

    def __enter__(self) -> Self:
        self.start()
        return self

    def __exit__(self, exc_type: object, exc_val: object, exc_tb: object) -> None:
        self.close()


def start_split_relay(listen_path: str, agent_path: str, delay_seconds: float) -> FramingRelay:
    relay = FramingRelay(listen_path, agent_path, delay_seconds)
    relay.start()
    return relay


def wait_for_socket(socket_path: str, timeout_seconds: float = 5.0) -> bool:
    """Wait until an AF_UNIX socket accepts connections using monotonic time (TOCTOU-safe)."""
    deadline = time.monotonic() + timeout_seconds
    while time.monotonic() < deadline:
        probe_socket = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        try:
            probe_socket.settimeout(0.2)
            probe_socket.connect(socket_path)
            return True
        except OSError:
            time.sleep(0.02)
        finally:
            close_quietly(probe_socket)
    return False


def compile_reassemble_relay(output_binary: str, extra_flags: list[str] | None = None) -> str:
    """Compile the shared C reassembly relay binary from reassemble_relay.c + ssh_agent_framer.c."""
    compiler_command = [
        "cc",
        "-O2",
        "-Wall",
        "-Wextra",
        "-Werror",
        "-pthread",
        *(extra_flags or []),
        "-o",
        output_binary,
        str(SCRIPT_DIR / "reassemble_relay.c"),
        str(SCRIPT_DIR / "ssh_agent_framer.c"),
    ]
    subprocess.run(compiler_command, check=True)
    return output_binary


class IsolatedStepWorkdir:
    """Provides a per-step isolated directory so repeated runs never collide on .sig files."""

    def __init__(self, root_directory: str, step_name: str) -> None:
        safe_name = "".join(ch if ch.isalnum() or ch in "-_" else "_" for ch in step_name)
        self.path = Path(root_directory) / f"step_{safe_name}_{os.getpid()}_{time.monotonic_ns()}"
        self.path.mkdir(parents=True, exist_ok=True)


def sign_once(
    socket_path: str,
    pubkey_path: str,
    workdir: str,
    sequence_index: int,
    step_tag: str = "default",
) -> tuple[bool, str]:
    safe_tag = "".join(ch if ch.isalnum() or ch in "-_" else "_" for ch in step_tag)
    message_path = Path(workdir) / f"msg_{safe_tag}_{sequence_index}"
    signature_path = Path(f"{message_path}.sig")
    if signature_path.exists():
        signature_path.unlink()
    message_path.write_text(f"test-{safe_tag}-{sequence_index}\n", encoding="utf-8")

    try:
        completed = subprocess.run(
            ["ssh-keygen", "-Y", "sign", "-n", "file", "-f", pubkey_path, str(message_path)],
            env=dict(os.environ, SSH_AUTH_SOCK=socket_path),
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=SIGN_TIMEOUT_SECONDS,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return False, f"timeout after {SIGN_TIMEOUT_SECONDS}s"

    error_detail = ""
    if completed.returncode != 0:
        stderr_lines = completed.stderr.splitlines()
        relevant_lines = [line for line in stderr_lines if "agent" in line or "key" in line] or stderr_lines
        error_detail = relevant_lines[0] if relevant_lines else f"exit {completed.returncode}"
    return completed.returncode == 0, error_detail


def report(label: str, result_text: str, detail: str = "") -> None:
    print(f"  {label:<24} {result_text:<11} {detail}")


def terminate_process_bounded(process: subprocess.Popen[bytes] | subprocess.Popen[str]) -> None:
    if process.poll() is not None:
        return
    process.terminate()
    try:
        process.wait(timeout=PROCESS_STOP_TIMEOUT_SECONDS)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait(timeout=PROCESS_STOP_TIMEOUT_SECONDS)


class SigningExperimentRunner:
    """Runs sequential, concurrent, git commit -S, and OpenSSH control experiments."""

    def __init__(self, pubkey_path: str, root_workdir: str) -> None:
        self.pubkey_path = pubkey_path
        self.root_workdir = root_workdir

    def run_sequential(self, label: str, socket_path: str, runs: int, pubkey_override: str | None = None) -> tuple[int, int]:
        step_dir = IsolatedStepWorkdir(self.root_workdir, label)
        active_pubkey = pubkey_override or self.pubkey_path
        success_count = 0
        last_error = ""
        for run_index in range(runs):
            succeeded, error_detail = sign_once(socket_path, active_pubkey, str(step_dir.path), run_index, label)
            if succeeded:
                success_count += 1
            elif error_detail:
                last_error = error_detail
        report(label, f"{success_count}/{runs} ok", last_error)
        return success_count, runs

    def run_concurrent(self, label: str, socket_path: str, concurrency: int, rounds: int) -> tuple[int, int]:
        step_dir = IsolatedStepWorkdir(self.root_workdir, f"load_{label}")
        total_requests = 0
        failed_requests = 0
        with concurrent.futures.ThreadPoolExecutor(max_workers=concurrency) as executor:
            for round_index in range(rounds):
                futures = [
                    executor.submit(
                        sign_once,
                        socket_path,
                        self.pubkey_path,
                        str(step_dir.path),
                        round_index * concurrency + worker_index,
                        label,
                    )
                    for worker_index in range(concurrency)
                ]
                results = [future.result() for future in futures]
                total_requests += len(results)
                failed_requests += sum(1 for succeeded, _ in results if not succeeded)
        passed_requests = total_requests - failed_requests
        report(label, f"{passed_requests}/{total_requests} ok")
        return passed_requests, total_requests

    def run_git_commit(self, label: str, socket_path: str) -> int:
        repo_path = IsolatedStepWorkdir(self.root_workdir, f"repo_{label}").path
        subprocess.run(["git", "init", "-q", str(repo_path)], check=True, stdin=subprocess.DEVNULL)
        completed = subprocess.run(
            [
                "git",
                "-C",
                str(repo_path),
                "-c",
                "user.name=t",
                "-c",
                "user.email=t@example.com",
                "-c",
                "gpg.format=ssh",
                "-c",
                f"user.signingkey={self.pubkey_path}",
                "commit",
                "-q",
                "-S",
                "--allow-empty",
                "-m",
                "test",
            ],
            env=dict(os.environ, SSH_AUTH_SOCK=socket_path),
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=SIGN_TIMEOUT_SECONDS,
            check=False,
        )
        detail = " / ".join(
            line for line in completed.stderr.splitlines() if "agent" in line or "fatal" in line
        )
        report(label, f"exit {completed.returncode}", detail)
        return completed.returncode


def parse_arguments(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("pubkey", help="public key of a Secretive key (.pub)")
    parser.add_argument("--agent", default=DEFAULT_AGENT, help="Secretive agent socket")
    parser.add_argument("--delay", type=float, default=0.05, help="gap between length and body, seconds")
    parser.add_argument("--runs", type=int, default=5)
    parser.add_argument("--concurrency", type=int, default=16)
    parser.add_argument("--rounds", type=int, default=3)
    parsed = parser.parse_args(argv)

    if parsed.delay < 0.0:
        parser.error("--delay must be >= 0")
    if parsed.runs < 1:
        parser.error("--runs must be >= 1")
    if parsed.concurrency < 1:
        parser.error("--concurrency must be >= 1")
    if parsed.rounds < 1:
        parser.error("--rounds must be >= 1")
    return parsed


def main(argv: list[str] | None = None) -> int:
    parsed = parse_arguments(argv)
    pubkey_path = os.path.abspath(os.path.expanduser(parsed.pubkey))
    if not os.path.isfile(pubkey_path):
        sys.exit(f"public key file not found: {pubkey_path}")

    ssh_version = subprocess.run(
        ["ssh", "-V"], capture_output=True, text=True, stdin=subprocess.DEVNULL, check=False
    ).stderr.strip()
    print(f"ssh: {ssh_version}")
    print(f"macOS: {platform.mac_ver()[0]} {platform.machine()}")
    print(f"gap: {parsed.delay}s")

    child_processes: list[subprocess.Popen[bytes]] = []
    relays: list[FramingRelay] = []
    with tempfile.TemporaryDirectory(prefix="sr-", dir="/tmp") as temp_root:  # ---- 3
        try:
            relay_binary = os.path.join(temp_root, "reassemble_relay")
            compile_reassemble_relay(relay_binary)  # ---- 4

            reassemble_socket = os.path.join(temp_root, "fix.sock")
            child_processes.append(
                subprocess.Popen(
                    [relay_binary, reassemble_socket, parsed.agent],
                    stdin=subprocess.DEVNULL,
                )
            )
            if not wait_for_socket(reassemble_socket):
                sys.exit("reassembly relay did not start")

            split_direct_relay = start_split_relay(
                os.path.join(temp_root, "split.sock"), parsed.agent, parsed.delay
            )
            relays.append(split_direct_relay)
            split_fixed_relay = start_split_relay(
                os.path.join(temp_root, "split-fix.sock"), reassemble_socket, parsed.delay
            )
            relays.append(split_fixed_relay)

            runner = SigningExperimentRunner(pubkey_path, temp_root)
            print("\nsequential signs")
            runner.run_sequential("direct", parsed.agent, parsed.runs)
            runner.run_sequential("split", split_direct_relay.listen_path, parsed.runs)  # ---- 5
            runner.run_sequential("split + reassemble", split_fixed_relay.listen_path, parsed.runs)  # ---- 6

            print(f"\nload: {parsed.concurrency} concurrent signs x {parsed.rounds} rounds, no artificial gap")
            runner.run_concurrent("direct", parsed.agent, parsed.concurrency, parsed.rounds)
            runner.run_concurrent("reassemble", reassemble_socket, parsed.concurrency, parsed.rounds)

            print("\ngit commit -S")
            runner.run_git_commit("split", split_direct_relay.listen_path)
            runner.run_git_commit("split + reassemble", split_fixed_relay.listen_path)

            print("\ncontrol: OpenSSH ssh-agent, throwaway ed25519 key")
            control_agent_socket = os.path.join(temp_root, "ssh-agent.sock")
            child_processes.append(
                subprocess.Popen(
                    ["ssh-agent", "-D", "-a", control_agent_socket],
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
            )
            if not wait_for_socket(control_agent_socket):
                sys.exit("ssh-agent did not start")
            control_key_path = os.path.join(temp_root, "control_key")
            subprocess.run(
                ["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", control_key_path],
                check=True,
                stdin=subprocess.DEVNULL,
            )
            subprocess.run(
                ["ssh-add", "-q", control_key_path],
                env=dict(os.environ, SSH_AUTH_SOCK=control_agent_socket),
                check=True,
                stdin=subprocess.DEVNULL,
            )
            split_agent_relay = start_split_relay(
                os.path.join(temp_root, "split-agent.sock"), control_agent_socket, parsed.delay
            )
            relays.append(split_agent_relay)
            runner.run_sequential(
                "split -> ssh-agent",
                split_agent_relay.listen_path,
                parsed.runs,
                pubkey_override=f"{control_key_path}.pub",
            )  # ---- 7
        finally:
            for relay in relays:
                relay.close()
            for process in child_processes:
                terminate_process_bounded(process)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())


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
# 4 공유 C 재조립 릴레이를 컴파일한다
#   설명: reassemble_relay.c와 ssh_agent_framer.c를 -Wall -Wextra -Werror로 컴파일한다. 힙 버퍼와 경계 검증을 사용해 보조 스레드 스택 압박과 FD 누수를 방지한다.
#   관련: framing_demo.c, ssh_agent_framer.c
# 5 분할 릴레이 직결: 실패가 기대 결과
#   설명: ssh-keygen -> 분할 릴레이 -> Secretive. Secretive의 short read 결함 때문에 "communication with agent failed"로 실패하는 것이 기대 결과다.
#   관련: troubleshooting-1.md
# 6 분할 + 재조립: 성공이 기대 결과
#   설명: 같은 분할 릴레이 뒤에 재조립 릴레이를 두면 모든 서명이 성공해야 한다. 5와 6의 대비가 원인이 수신 측 프레이밍이라는 증거다.
# 7 대조군: OpenSSH ssh-agent
#   설명: 일회용 ed25519 키를 넣은 OpenSSH ssh-agent 앞에 같은 분할 릴레이를 두어 성공해야 한다. 분할 자체는 정상 에이전트가 견디는 입력임을 보여 준다.
