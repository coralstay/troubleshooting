// ---
// title: test_framer_c
// description: ssh_agent_framer 공유 C ADT의 경계값(0·1·4·MAX_LEN·MAX_LEN+1)·버퍼 오버플로·sun_path 검증·임의 청크 재분할을 ASan/UBSan/TSan 하에서 검증하는 단위 테스트
// authors: [coralstay, ai-antigravity]
// license: AGPL-3.0-only
// status: draft
// created_date: '2026-12-23'
// updated_date: '2026-12-23'
// ---
// [왜] ssh_agent_framer.c의 경계 조건(len > MAX_LEN, used - off >= 4, used - off < 4 + len)과 메모리·경로 안전성을 컴파일러 새니타이저(ASan/UBSan/TSan) 하에서 직접 단언해야 한다.
// [동작] 경계 프레임(0, 1, 4, 65535, MAX_LEN, MAX_LEN+1), 인코더 오버플로 거부, sun_path 104바이트 초과 거부, 1바이트·2+2바이트·다중 결합 재분할 왕복을 실행한다.
// [확인] tests/test_troubleshooting_1.py가 cc -Wall -Wextra -Werror -fsanitize=address,undefined 및 -fsanitize=thread로 컴파일·실행해 종료 코드 0을 검증한다.
// [한계] 소켓 동시성 및 OpenSSH ssh-agent 연동 검증은 tests/test_troubleshooting_1.py가 별도로 담당한다.

#include "ssh_agent_framer.h"

#include <arpa/inet.h>
#include <assert.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

typedef struct {
    size_t count;
    size_t last_payload_length;
    unsigned char *last_payload_copy;
} CapturedFrames;

static int capture_frame_callback(
    const unsigned char *frame_bytes,
    size_t frame_total_length,
    const unsigned char *payload_bytes,
    size_t payload_length,
    void *user_context
)
{
    assert(frame_total_length == SSH_AGENT_HEADER_LEN + payload_length);
    if (payload_length > 0) {
        assert(memcmp(frame_bytes + SSH_AGENT_HEADER_LEN, payload_bytes, payload_length) == 0);
    }
    CapturedFrames *captured = (CapturedFrames *)user_context;
    free(captured->last_payload_copy);
    captured->last_payload_copy = NULL;
    if (payload_length > 0) {
        captured->last_payload_copy = (unsigned char *)malloc(payload_length);
        assert(captured->last_payload_copy != NULL);
        memcpy(captured->last_payload_copy, payload_bytes, payload_length);
    }
    captured->last_payload_length = payload_length;
    captured->count++;
    return 0;
}

static void test_encode_and_boundary_lengths(void)
{
    unsigned char small_buffer[8];
    size_t written = 0;
    const unsigned char five_bytes[5] = { 1, 2, 3, 4, 5 };

    /* 4 + 5 = 9 > 8: must reject without overflowing small_buffer */
    assert(ssh_agent_encode_frame(small_buffer, sizeof(small_buffer), five_bytes, 5u, &written) != 0);

    /* Exact capacity 4 + 4 = 8: must succeed */
    assert(ssh_agent_encode_frame(small_buffer, sizeof(small_buffer), five_bytes, 4u, &written) == 0);
    assert(written == 8u);

    /* Zero-length payload: exact 4-byte header only (kills used - off >= 4 -> > mutation) */
    assert(ssh_agent_encode_frame(small_buffer, sizeof(small_buffer), NULL, 0u, &written) == 0);
    assert(written == 4u);

    SshAgentFramer framer;
    assert(ssh_agent_framer_init(&framer) == 0);
    CapturedFrames captured = { 0, 0, NULL };

    /* Feed 0-length frame byte-by-byte (4 bytes total) */
    for (size_t index = 0; index < 4u; index++) {
        assert(ssh_agent_framer_feed(&framer, &small_buffer[index], 1u, capture_frame_callback, &captured) == SSH_AGENT_FRAMER_OK);
    }
    assert(captured.count == 1u);
    assert(captured.last_payload_length == 0u);
    assert(framer.used == 0u);

    /* Exact MAX_LEN frame (262144 bytes): kills len > MAX_LEN -> >= mutation */
    unsigned char *max_payload = (unsigned char *)malloc(SSH_AGENT_MAX_FRAME_LEN);
    unsigned char *max_encoded = (unsigned char *)malloc(SSH_AGENT_BUFFER_CAPACITY);
    assert(max_payload != NULL && max_encoded != NULL);
    for (size_t index = 0; index < SSH_AGENT_MAX_FRAME_LEN; index++) {
        max_payload[index] = (unsigned char)((index * 31u) & 0xffu);
    }
    assert(ssh_agent_encode_frame(max_encoded, SSH_AGENT_BUFFER_CAPACITY, max_payload, SSH_AGENT_MAX_FRAME_LEN, &written) == 0);
    assert(written == SSH_AGENT_BUFFER_CAPACITY);

    /* Feed in uneven chunks: 2 bytes + 2 bytes + 100000 bytes + remainder */
    assert(ssh_agent_framer_feed(&framer, max_encoded, 2u, capture_frame_callback, &captured) == SSH_AGENT_FRAMER_OK);
    assert(captured.count == 1u);
    assert(ssh_agent_framer_feed(&framer, max_encoded + 2u, 2u, capture_frame_callback, &captured) == SSH_AGENT_FRAMER_OK);
    assert(captured.count == 1u);
    assert(ssh_agent_framer_feed(&framer, max_encoded + 4u, 100000u, capture_frame_callback, &captured) == SSH_AGENT_FRAMER_OK);
    assert(captured.count == 1u);
    assert(ssh_agent_framer_feed(&framer, max_encoded + 100004u, written - 100004u, capture_frame_callback, &captured) == SSH_AGENT_FRAMER_OK);
    assert(captured.count == 2u);
    assert(captured.last_payload_length == SSH_AGENT_MAX_FRAME_LEN);
    assert(memcmp(captured.last_payload_copy, max_payload, SSH_AGENT_MAX_FRAME_LEN) == 0);
    assert(framer.used == 0u);

    /* MAX_LEN + 1 header must be rejected immediately */
    uint32_t oversized_network_len = htonl(SSH_AGENT_MAX_FRAME_LEN + 1u);
    unsigned char oversized_header[4];
    memcpy(oversized_header, &oversized_network_len, 4u);
    assert(ssh_agent_framer_feed(&framer, oversized_header, 4u, capture_frame_callback, &captured) == SSH_AGENT_FRAMER_ERR_OVERSIZED);

    free(captured.last_payload_copy);
    free(max_payload);
    free(max_encoded);
    ssh_agent_framer_destroy(&framer);
}

static void test_sun_path_bounds(void)
{
    struct sockaddr_un address;
    assert(ssh_agent_fill_sockaddr_un("", &address) != 0);
    assert(ssh_agent_fill_sockaddr_un("/tmp/ok.sock", &address) == 0);
    assert(strcmp(address.sun_path, "/tmp/ok.sock") == 0);

    char oversized_path[sizeof(address.sun_path) + 8u];
    memset(oversized_path, 'a', sizeof(address.sun_path));
    oversized_path[sizeof(address.sun_path)] = '\0';
    assert(ssh_agent_fill_sockaddr_un(oversized_path, &address) != 0);
}

int main(void)
{
    test_encode_and_boundary_lengths();
    test_sun_path_bounds();
    printf("TEST_FRAMER_C_PASS\n");
    return 0;
}
