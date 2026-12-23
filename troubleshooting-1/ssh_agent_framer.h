// ---
// title: ssh_agent_framer_header
// description: SSH 에이전트 길이 접두 프레임(4바이트 big-endian + 본문) 누적·추출·검증을 위한 공유 C ADT 헤더
// authors: [coralstay, ai-antigravity]
// license: AGPL-3.0-only
// status: draft
// created_date: '2026-12-23'
// updated_date: '2026-12-23'
// ---
// [왜] framing_demo.c와 secretive_repro.py의 재조립 릴레이가 프레이밍 로직을 중복 구현해 스택 버퍼 오버플로·512KiB 스레드 스택 압박·sun_path 절삭 위험을 공유했으므로 단일 공유 C ADT로 통합해야 한다.
// [동작] 힙 버퍼 기반 SshAgentFramer 컨텍스트, 경계 검사 프레임 인코더, EINTR 안전 읽기/쓰기, sun_path 길이 검증, POSIX nanosleep 유틸리티 인터페이스를 선언한다.
// [확인] tests/test_troubleshooting_1.py가 clang -Wall -Wextra -Werror -fsanitize=address,undefined 및 -fsanitize=thread 하에서 전 함수와 경계 조건을 검증한다.
// [한계] OpenSSH AGENT_MAX_LEN(256KiB) 상한을 따르며 SSH 프로토콜 내부 페이로드 의미 해석은 수행하지 않는다.

#ifndef SSH_AGENT_FRAMER_H
#define SSH_AGENT_FRAMER_H

#include <stddef.h>
#include <stdint.h>
#include <sys/types.h>
#include <sys/un.h>

#define SSH_AGENT_HEADER_LEN 4u
#define SSH_AGENT_MAX_FRAME_LEN (256u * 1024u)
#define SSH_AGENT_BUFFER_CAPACITY (SSH_AGENT_HEADER_LEN + SSH_AGENT_MAX_FRAME_LEN)

typedef enum {
    SSH_AGENT_FRAMER_OK = 0,
    SSH_AGENT_FRAMER_ERR_OVERSIZED = -1,
    SSH_AGENT_FRAMER_ERR_INVALID = -2,
    SSH_AGENT_FRAMER_ERR_CALLBACK = -3
} SshAgentFramerStatus;

typedef int (*SshAgentFrameCallback)(
    const unsigned char *frame_bytes,
    size_t frame_total_length,
    const unsigned char *payload_bytes,
    size_t payload_length,
    void *user_context
);

typedef struct {
    unsigned char *buffer;
    size_t capacity;
    size_t used;
} SshAgentFramer;

int ssh_agent_framer_init(SshAgentFramer *framer);
void ssh_agent_framer_destroy(SshAgentFramer *framer);
SshAgentFramerStatus ssh_agent_framer_feed(
    SshAgentFramer *framer,
    const unsigned char *input_bytes,
    size_t input_length,
    SshAgentFrameCallback callback,
    void *user_context
);

int ssh_agent_encode_frame(
    unsigned char *output_buffer,
    size_t output_capacity,
    const unsigned char *payload_bytes,
    size_t payload_length,
    size_t *out_written_length
);

int ssh_agent_write_all(int file_descriptor, const unsigned char *data_bytes, size_t byte_length);
ssize_t ssh_agent_read_eintr(int file_descriptor, unsigned char *output_buffer, size_t max_bytes);
int ssh_agent_fill_sockaddr_un(const char *socket_path, struct sockaddr_un *out_address);
void ssh_agent_sleep_millis(unsigned int sleep_milliseconds);

#endif
