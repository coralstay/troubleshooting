# ---
# title: test-troubleshooting-1
# description: troubleshooting-1 C 공유 ADT 새니타이저(ASan/UBSan/TSan)·OpenSSH ssh-agent 멱등성·차분·메타모픽·페어와이즈·FD 누수 오프라인 테스트 스위트
# authors: [coralstay, ai-antigravity]
# license: AGPL-3.0-only
# status: draft
# created_date: '2026-12-23'
# updated_date: '2026-12-24'
# ---
# [왜] DRAFT-3과 DRAFT-4에서 확인된 .sig 충돌·대화형 행·스택 버퍼 오버플로·pthread UB·FD 누수·프레이밍 경계 회귀를 Secretive 실기 없이 오프라인과 CI에서 자동 차단해야 한다.
# [동작] ASan/UBSan/TSan C 컴파일·실행, 동시 framing_demo /tmp 무잔여 검증, OpenSSH ssh-agent 다단계 sign_once 멱등성, 4-way 차분, 임의 청크 메타모픽 왕복, 페어와이즈, 연결 실패 FD 누수·32-클라이언트 동시 프록시를 검증한다.
# [확인] python3 -B -m unittest discover -s tests -p "test_*.py" -v 및 GitHub Actions ci.yml 통과로 검증한다.
# [한계] macOS Secure Enclave 하드웨어 서명(Secretive 앱)은 제외하고 로컬 OpenSSH ssh-agent 및 AF_UNIX 모의 에코 서버로 계약을 검증한다.
"""Offline regression, sanitizer, metamorphic, differential, and concurrency tests for troubleshooting-1."""

from __future__ import annotations

import concurrent.futures
import errno
import importlib.util
import itertools
import os
import random
import shutil
import socket
import struct
import subprocess
import tempfile
import threading
import unittest
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from typing import Self

REPO_ROOT = Path(__file__).resolve().parent.parent
INCIDENT_1_DIR = REPO_ROOT / "troubleshooting-1"


def _load_secretive_repro_module():
    module_path = INCIDENT_1_DIR / "secretive_repro.py"
    spec = importlib.util.spec_from_file_location("secretive_repro_mod", module_path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _encode_frame(payload: bytes) -> bytes:
    return struct.pack(">I", len(payload)) + payload


class _MockEchoFrameServer:
    """AF_UNIX mock server that echoes each complete length-prefixed frame back to the client."""

    def __init__(self, socket_path: str, repro_mod: object) -> None:
        self.socket_path = socket_path
        self.repro_mod = repro_mod
        self.received_frames: list[bytes] = []
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._server: socket.socket | None = None
        self._thread: threading.Thread | None = None

    def __enter__(self) -> Self:
        if os.path.exists(self.socket_path):
            os.unlink(self.socket_path)
        self._server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self._server.bind(self.socket_path)
        self._server.listen(64)
        self._server.settimeout(0.2)
        self._thread = threading.Thread(target=self._serve_loop, daemon=True)
        self._thread.start()
        return self

    def _serve_loop(self) -> None:
        assert self._server is not None
        while not self._stop.is_set():
            try:
                conn, _ = self._server.accept()
            except TimeoutError:
                continue
            except OSError:
                break
            threading.Thread(target=self._handle_client, args=(conn,), daemon=True).start()

    def _handle_client(self, conn: socket.socket) -> None:
        try:
            while True:
                header = self.repro_mod.recv_exact(conn, 4)
                if header is None:
                    break
                payload_length = struct.unpack(">I", header)[0]
                payload = self.repro_mod.recv_exact(conn, payload_length)
                if payload is None:
                    break
                with self._lock:
                    self.received_frames.append(payload)
                conn.sendall(header + payload)
        except OSError:
            pass
        finally:
            self.repro_mod.close_quietly(conn)

    def __exit__(self, exc_type: object, exc_val: object, exc_tb: object) -> None:
        self._stop.set()
        if self._server is not None:
            self.repro_mod.close_quietly(self._server)
        if self._thread is not None:
            self._thread.join(timeout=2.0)
        if os.path.exists(self.socket_path):
            try:
                os.unlink(self.socket_path)
            except OSError:
                pass


def _roundtrip_frames(
    repro_mod: object,
    socket_path: str,
    frames: list[bytes],
    chunk_sizes: list[int],
) -> list[bytes]:
    stream = b"".join(_encode_frame(frame) for frame in frames)
    client = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    client.settimeout(5.0)
    client.connect(socket_path)
    try:
        offset = 0
        chunk_cycle = itertools.cycle(chunk_sizes)
        while offset < len(stream):
            step = next(chunk_cycle)
            client.sendall(stream[offset : offset + step])
            offset += step
        client.shutdown(socket.SHUT_WR)

        echoed: list[bytes] = []
        for _ in frames:
            header = repro_mod.recv_exact(client, 4)
            assert header is not None, "truncated reply header"
            length = struct.unpack(">I", header)[0]
            payload = repro_mod.recv_exact(client, length)
            assert payload is not None, "truncated reply body"
            echoed.append(payload)
        return echoed
    finally:
        repro_mod.close_quietly(client)


class TestTroubleshooting1Hardening(unittest.TestCase):
    """Verify C safety/sanitizers, Python relay reliability, and framing invariants offline."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.repro = _load_secretive_repro_module()

    def _compile_and_run_c_binaries(self, sanitizer_flags: list[str], temp_dir: Path) -> None:
        test_bin = temp_dir / "test_framer_c"
        demo_bin = temp_dir / "framing_demo"
        relay_bin = temp_dir / "reassemble_relay"
        common = ["cc", "-O1", "-g", "-Wall", "-Wextra", "-Werror", "-pthread", *sanitizer_flags]

        subprocess.run(
            [*common, "-o", str(test_bin), str(INCIDENT_1_DIR / "test_framer_c.c"), str(INCIDENT_1_DIR / "ssh_agent_framer.c")],
            check=True,
        )
        subprocess.run(
            [*common, "-o", str(demo_bin), str(INCIDENT_1_DIR / "framing_demo.c"), str(INCIDENT_1_DIR / "ssh_agent_framer.c")],
            check=True,
        )
        subprocess.run(
            [*common, "-o", str(relay_bin), str(INCIDENT_1_DIR / "reassemble_relay.c"), str(INCIDENT_1_DIR / "ssh_agent_framer.c")],
            check=True,
        )

        framer_result = subprocess.run([str(test_bin)], capture_output=True, text=True, check=True)
        self.assertIn("TEST_FRAMER_C_PASS", framer_result.stdout)

        # Run two concurrent framing_demo processes and verify zero /tmp/framing_demo.sock residue
        stale_socket = Path("/tmp/framing_demo.sock")
        if stale_socket.exists():
            stale_socket.unlink()
        proc_a = subprocess.Popen([str(demo_bin)], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        proc_b = subprocess.Popen([str(demo_bin)], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        out_a, err_a = proc_a.communicate(timeout=15)
        out_b, err_b = proc_b.communicate(timeout=15)
        self.assertEqual(proc_a.returncode, 0, f"demo A failed: {err_a}\n{out_a}")
        self.assertEqual(proc_b.returncode, 0, f"demo B failed: {err_b}\n{out_b}")
        self.assertFalse(stale_socket.exists(), "/tmp/framing_demo.sock must never be created")

    def test_c_asan_ubsan_and_concurrent_framing_demo(self) -> None:
        with tempfile.TemporaryDirectory(prefix="ts1-asan-", dir="/tmp") as tmp:
            self._compile_and_run_c_binaries(["-fsanitize=address,undefined"], Path(tmp))

    def test_c_tsan_32_concurrent_clients_proxy_stress(self) -> None:
        with tempfile.TemporaryDirectory(prefix="ts1-tsan-", dir="/tmp") as tmp:
            tmp_path = Path(tmp)
            relay_bin = tmp_path / "reassemble_relay_tsan"
            compile_probe = subprocess.run(
                [
                    "cc",
                    "-O1",
                    "-g",
                    "-Wall",
                    "-Wextra",
                    "-Werror",
                    "-pthread",
                    "-fsanitize=thread",
                    "-o",
                    str(relay_bin),
                    str(INCIDENT_1_DIR / "reassemble_relay.c"),
                    str(INCIDENT_1_DIR / "ssh_agent_framer.c"),
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            if compile_probe.returncode != 0:
                self.skipTest(f"TSan unsupported on this toolchain: {compile_probe.stderr.strip()}")

            echo_sock = str(tmp_path / "echo.sock")
            relay_sock = str(tmp_path / "relay.sock")
            with _MockEchoFrameServer(echo_sock, self.repro):
                relay_proc = subprocess.Popen(
                    [str(relay_bin), relay_sock, echo_sock],
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    text=True,
                )
                try:
                    self.assertTrue(self.repro.wait_for_socket(relay_sock, timeout_seconds=5.0))

                    def worker(worker_id: int) -> list[bytes]:
                        payloads = [f"worker-{worker_id}-req-{idx}".encode() for idx in range(3)]
                        return _roundtrip_frames(self.repro, relay_sock, payloads, [2, 2, 3, 5])

                    with concurrent.futures.ThreadPoolExecutor(max_workers=32) as pool:
                        outputs = list(pool.map(worker, range(32)))
                    for worker_id, echoed in enumerate(outputs):
                        expected = [f"worker-{worker_id}-req-{idx}".encode() for idx in range(3)]
                        self.assertEqual(echoed, expected)
                finally:
                    self.repro.terminate_process_bounded(relay_proc)
                    _, stderr_text = relay_proc.communicate(timeout=5)
                self.assertNotIn("ThreadSanitizer", stderr_text)

    def test_metamorphic_rechunking_differential_and_pairwise(self) -> None:
        rng = random.Random(20261223)
        with tempfile.TemporaryDirectory(prefix="ts1-prop-", dir="/tmp") as tmp:
            tmp_path = Path(tmp)
            relay_bin = str(tmp_path / "reassemble_relay")
            self.repro.compile_reassemble_relay(relay_bin, ["-fsanitize=address,undefined"])

            echo_sock = str(tmp_path / "echo.sock")
            c_relay_sock = str(tmp_path / "c.sock")
            py_split_sock = str(tmp_path / "py.sock")
            split_to_c_sock = str(tmp_path / "split-c.sock")

            with _MockEchoFrameServer(echo_sock, self.repro):
                c_proc = subprocess.Popen([relay_bin, c_relay_sock, echo_sock], stdin=subprocess.DEVNULL)
                try:
                    self.assertTrue(self.repro.wait_for_socket(c_relay_sock))
                    with self.repro.FramingRelay(py_split_sock, echo_sock, 0.0), self.repro.FramingRelay(
                        split_to_c_sock, c_relay_sock, 0.0
                    ):
                        # 1. Metamorphic + 4-way differential across boundary and random lengths
                        frame_sets = [
                            [b"", b"a", b"1234", b"SIGN_REQUEST", b"LIST_KEYS"],
                            [rng.randbytes(length) for length in (0, 1, 4, 17, 4096, 65535)],
                            [b"x" * self.repro.MAX_FRAME_LENGTH],
                        ]
                        chunk_schedules = [[1], [2, 2, 1], [3, 7, 13], [65536]]
                        for frames in frame_sets:
                            direct_out = _roundtrip_frames(self.repro, echo_sock, frames, [65536])
                            self.assertEqual(direct_out, frames)
                            for schedule in chunk_schedules:
                                if sum(len(f) for f in frames) > 10000 and schedule == [1]:
                                    continue
                                for target_sock in (c_relay_sock, py_split_sock, split_to_c_sock):
                                    observed = _roundtrip_frames(self.repro, target_sock, frames, schedule)
                                    self.assertEqual(observed, direct_out)

                        # 2. Oversized MAX_LEN + 1 rejection on both C relay and Python FramingRelay
                        oversized_header = struct.pack(">I", self.repro.MAX_FRAME_LENGTH + 1)
                        for target_sock in (c_relay_sock, py_split_sock):
                            sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
                            sock.settimeout(2.0)
                            sock.connect(target_sock)
                            try:
                                sock.sendall(oversized_header)
                                try:
                                    sock.shutdown(socket.SHUT_WR)
                                except OSError as shutdown_exc:
                                    # Peer relay may close immediately on rejecting oversized header (macOS ENOTCONN).
                                    if shutdown_exc.errno not in (errno.ENOTCONN, errno.EPIPE):
                                        raise
                                try:
                                    observed_after_reject = sock.recv(16)
                                except ConnectionResetError:
                                    observed_after_reject = b""
                                self.assertEqual(observed_after_reject, b"")
                            finally:
                                self.repro.close_quietly(sock)
                finally:
                    self.repro.terminate_process_bounded(c_proc)

    def test_connect_failure_recovery_and_zero_fd_leak(self) -> None:
        with tempfile.TemporaryDirectory(prefix="ts1-fd-", dir="/tmp") as tmp:
            tmp_path = Path(tmp)
            relay_bin = str(tmp_path / "reassemble_relay")
            self.repro.compile_reassemble_relay(relay_bin, ["-fsanitize=address,undefined"])

            missing_agent = str(tmp_path / "does-not-exist.sock")
            py_sock = str(tmp_path / "py-bad.sock")
            c_sock = str(tmp_path / "c-bad.sock")

            # Launch C relay with tight ulimit -n 48 and hit connect-failure 80 times
            c_proc = subprocess.Popen(
                [
                    "sh",
                    "-c",
                    'ulimit -n 48 && exec "$1" "$2" "$3"',
                    "--",
                    relay_bin,
                    c_sock,
                    missing_agent,
                ],
                stdin=subprocess.DEVNULL,
            )
            try:
                self.assertTrue(self.repro.wait_for_socket(c_sock))
                for _ in range(80):
                    client = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
                    client.settimeout(2.0)
                    client.connect(c_sock)
                    try:
                        client.recv(16)
                    finally:
                        self.repro.close_quietly(client)
                self.assertIsNone(c_proc.poll(), "C relay crashed or hit EMFILE on repeated connect failures")
            finally:
                self.repro.terminate_process_bounded(c_proc)

            # Verify Python FramingRelay also survives connect failures cleanly without stopping accept loop
            with self.repro.FramingRelay(py_sock, missing_agent, 0.0):
                for _ in range(25):
                    client = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
                    client.settimeout(2.0)
                    client.connect(py_sock)
                    try:
                        client.recv(16)
                    finally:
                        self.repro.close_quietly(client)

    def test_openssh_agent_multistage_sign_once_idempotency(self) -> None:
        if not (shutil.which("ssh-agent") and shutil.which("ssh-keygen") and shutil.which("ssh-add")):
            self.skipTest("OpenSSH tools unavailable")

        with tempfile.TemporaryDirectory(prefix="ts1-ssh-", dir="/tmp") as tmp:
            tmp_path = Path(tmp)
            agent_sock = str(tmp_path / "agent.sock")
            relay_bin = str(tmp_path / "reassemble_relay")
            self.repro.compile_reassemble_relay(relay_bin)

            agent_proc = subprocess.Popen(
                ["ssh-agent", "-D", "-a", agent_sock],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            c_proc: subprocess.Popen[bytes] | None = None
            try:
                self.assertTrue(self.repro.wait_for_socket(agent_sock))
                key_path = str(tmp_path / "test_ed25519")
                subprocess.run(
                    ["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", key_path],
                    check=True,
                    stdin=subprocess.DEVNULL,
                )
                subprocess.run(
                    ["ssh-add", "-q", key_path],
                    env=dict(os.environ, SSH_AUTH_SOCK=agent_sock),
                    check=True,
                    stdin=subprocess.DEVNULL,
                )
                c_sock = str(tmp_path / "c-relay.sock")
                c_proc = subprocess.Popen([relay_bin, c_sock, agent_sock], stdin=subprocess.DEVNULL)
                self.assertTrue(self.repro.wait_for_socket(c_sock))

                split_sock = str(tmp_path / "split.sock")
                with self.repro.FramingRelay(split_sock, c_sock, 0.01):
                    # Repeated sign_once calls in the SAME directory must never hang on .sig Overwrite (y/n)?
                    for repeat in range(3):
                        ok_direct, err_direct = self.repro.sign_once(agent_sock, f"{key_path}.pub", tmp, 0, "same")
                        self.assertTrue(ok_direct, f"repeat {repeat} direct failed: {err_direct}")
                        ok_relay, err_relay = self.repro.sign_once(split_sock, f"{key_path}.pub", tmp, 0, "same")
                        self.assertTrue(ok_relay, f"repeat {repeat} split+reassemble failed: {err_relay}")
            finally:
                if c_proc is not None:
                    self.repro.terminate_process_bounded(c_proc)
                self.repro.terminate_process_bounded(agent_proc)


if __name__ == "__main__":
    unittest.main()
