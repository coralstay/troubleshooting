// ---
// title: ssh_agent_framer
// description: SSH 에이전트 길이 접두 프레임(uint32 big-endian + 본문) 경계 안전 누적·추출·소켓 입출력 구현
// authors: [coralstay, ai-antigravity]
// license: AGPL-3.0-only
// status: draft
// created_date: '2026-12-23'
// updated_date: '2026-12-23'
// ---
// [왜] 소켓 바이트 스트림의 short read 및 분할 도착을 스레드 안전하고 메모리 안전하게 재조립하면서 스택 오버플로·sun_path 절삭·EINTR 중단·usleep 폐기 문제를 제거해야 한다.
// [동작] 힙 할당 SshAgentFramer 버퍼에 임의 청크를 누적하고 완성된 모든 4+len 프레임을 콜백으로 방출한 뒤 미완성 잔여 바이트를 memmove로 보존한다.
// [확인] tests/test_troubleshooting_1.py의 ASan/UBSan/TSan·경계값(0, 1, MAX_LEN, MAX_LEN+1)·임의 청크 재분할 테스트로 검증한다.
// [한계] 단일 프레임 본문은 SSH_AGENT_MAX_FRAME_LEN(256KiB)으로 제한되며 초과 시 즉시 오류를 반환한다.

#include "ssh_agent_framer.h"

#include <arpa/inet.h>
#include <errno.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <unistd.h>

int ssh_agent_framer_init(SshAgentFramer *framer)
{
    if (framer == NULL) {
        return -1;
    }
    framer->buffer = (unsigned char *)malloc(SSH_AGENT_BUFFER_CAPACITY);
    if (framer->buffer == NULL) {
        framer->capacity = 0;
        framer->used = 0;
        return -1;
    }
    framer->capacity = SSH_AGENT_BUFFER_CAPACITY;
    framer->used = 0;
    return 0;
}

void ssh_agent_framer_destroy(SshAgentFramer *framer)
{
    if (framer == NULL) {
        return;
    }
    free(framer->buffer);
    framer->buffer = NULL;
    framer->capacity = 0;
    framer->used = 0;
}

static SshAgentFramerStatus ssh_agent_framer_drain(
    SshAgentFramer *framer,
    SshAgentFrameCallback callback,
    void *user_context
)
{
    size_t offset = 0;
    while (framer->used - offset >= SSH_AGENT_HEADER_LEN) {
        uint32_t network_length = 0;
        memcpy(&network_length, framer->buffer + offset, SSH_AGENT_HEADER_LEN);
        uint32_t payload_length = ntohl(network_length);
        if (payload_length > SSH_AGENT_MAX_FRAME_LEN) {
            framer->used = 0;
            return SSH_AGENT_FRAMER_ERR_OVERSIZED;
        }
        size_t total_frame_length = SSH_AGENT_HEADER_LEN + (size_t)payload_length;
        if (framer->used - offset < total_frame_length) {
            break;
        }
        if (callback != NULL) {
            int callback_status = callback(
                framer->buffer + offset,
                total_frame_length,
                framer->buffer + offset + SSH_AGENT_HEADER_LEN,
                (size_t)payload_length,
                user_context
            );
            if (callback_status != 0) {
                return SSH_AGENT_FRAMER_ERR_CALLBACK;
            }
        }
        offset += total_frame_length;
    }
    if (offset > 0) {
        size_t remaining_bytes = framer->used - offset;
        if (remaining_bytes > 0) {
            memmove(framer->buffer, framer->buffer + offset, remaining_bytes);
        }
        framer->used = remaining_bytes;
    }
    return SSH_AGENT_FRAMER_OK;
}

SshAgentFramerStatus ssh_agent_framer_feed(
    SshAgentFramer *framer,
    const unsigned char *input_bytes,
    size_t input_length,
    SshAgentFrameCallback callback,
    void *user_context
)
{
    if (framer == NULL || framer->buffer == NULL || framer->capacity < SSH_AGENT_BUFFER_CAPACITY) {
        return SSH_AGENT_FRAMER_ERR_INVALID;
    }
    if (input_length == 0) {
        return SSH_AGENT_FRAMER_OK;
    }
    if (input_bytes == NULL) {
        return SSH_AGENT_FRAMER_ERR_INVALID;
    }

    size_t consumed = 0;
    while (consumed < input_length) {
        size_t free_space = framer->capacity - framer->used;
        if (free_space == 0) {
            return SSH_AGENT_FRAMER_ERR_OVERSIZED;
        }
        size_t remaining_input = input_length - consumed;
        size_t chunk_length = remaining_input < free_space ? remaining_input : free_space;
        memcpy(framer->buffer + framer->used, input_bytes + consumed, chunk_length);
        framer->used += chunk_length;
        consumed += chunk_length;

        SshAgentFramerStatus status = ssh_agent_framer_drain(framer, callback, user_context);
        if (status != SSH_AGENT_FRAMER_OK) {
            return status;
        }
    }
    return SSH_AGENT_FRAMER_OK;
}

int ssh_agent_encode_frame(
    unsigned char *output_buffer,
    size_t output_capacity,
    const unsigned char *payload_bytes,
    size_t payload_length,
    size_t *out_written_length
)
{
    if (output_buffer == NULL || out_written_length == NULL) {
        return -1;
    }
    if (payload_length > SSH_AGENT_MAX_FRAME_LEN) {
        return -1;
    }
    if (payload_length > 0 && payload_bytes == NULL) {
        return -1;
    }
    size_t total_length = SSH_AGENT_HEADER_LEN + payload_length;
    if (total_length > output_capacity) {
        return -1;
    }
    uint32_t network_length = htonl((uint32_t)payload_length);
    memcpy(output_buffer, &network_length, SSH_AGENT_HEADER_LEN);
    if (payload_length > 0) {
        memcpy(output_buffer + SSH_AGENT_HEADER_LEN, payload_bytes, payload_length);
    }
    *out_written_length = total_length;
    return 0;
}

int ssh_agent_write_all(int file_descriptor, const unsigned char *data_bytes, size_t byte_length)
{
    size_t written_total = 0;
    while (written_total < byte_length) {
        ssize_t written_now = write(
            file_descriptor,
            data_bytes + written_total,
            byte_length - written_total
        );
        if (written_now < 0) {
            if (errno == EINTR) {
                continue;
            }
            return -1;
        }
        if (written_now == 0) {
            return -1;
        }
        written_total += (size_t)written_now;
    }
    return 0;
}

ssize_t ssh_agent_read_eintr(int file_descriptor, unsigned char *output_buffer, size_t max_bytes)
{
    for (;;) {
        ssize_t bytes_read = read(file_descriptor, output_buffer, max_bytes);
        if (bytes_read < 0 && errno == EINTR) {
            continue;
        }
        return bytes_read;
    }
}

int ssh_agent_fill_sockaddr_un(const char *socket_path, struct sockaddr_un *out_address)
{
    if (socket_path == NULL || out_address == NULL) {
        return -1;
    }
    size_t path_length = strlen(socket_path);
    if (path_length == 0 || path_length >= sizeof(out_address->sun_path)) {
        return -1;
    }
    memset(out_address, 0, sizeof(*out_address));
    out_address->sun_family = AF_UNIX;
    memcpy(out_address->sun_path, socket_path, path_length + 1);
    return 0;
}

void ssh_agent_sleep_millis(unsigned int sleep_milliseconds)
{
    struct timespec remaining_time;
    remaining_time.tv_sec = (time_t)(sleep_milliseconds / 1000u);
    remaining_time.tv_nsec = (long)((sleep_milliseconds % 1000u) * 1000000u);
    while (nanosleep(&remaining_time, &remaining_time) == -1 && errno == EINTR) {
        /* Retry remaining interval if interrupted by a signal. */
    }
}
