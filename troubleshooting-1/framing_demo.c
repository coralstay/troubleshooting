// ---
// title: framing_demo
// description: 같은 클라이언트 바이트 패턴을 read() 한 번을 메시지 하나로 보는 서버와 재조립하는 서버에 보내 short read 결함을 보여 주는 데모
// authors: [coralstay, ai-antigravity]
// license: AGPL-3.0-only
// status: draft
// task: TASK-1
// created_date: '2026-11-06'
// updated_date: '2026-12-23'
// ---
// [왜] short read 결함을 Secretive 없이 누구나 돌려 볼 수 있게, 'read 한 번 = 메시지 하나'로 다루는 서버와 제대로 모으는 서버를 나란히 둔 최소 예제가
//   필요했다(troubleshooting-1). 고정 /tmp 소켓 경로 충돌과 스택 버퍼·pthread UB를 제거하기 위해 socketpair와 공유 ssh_agent_framer ADT로 강화한다.
// [동작] 입력: 없음 → 처리: socketpair(AF_UNIX, SOCK_STREAM)로 4가지 분할 패턴을 buggy 서버(읽기 한 번을 메시지로 봄)와 fixed 서버(ssh_agent_framer로 누적·추출·상한 검사)에 보냄 → 출력: 서버별 결과 및 fixed 서버 기계 검증 종료 코드
// [확인] tests/test_troubleshooting_1.py가 clang -Wall -Wextra -Werror -fsanitize=address,undefined 및 -fsanitize=thread, 동시 2프로세스 실행, /tmp 잔여물 0건으로 검증한다.
// [한계] 프레이밍 동작만 재현한다 — 실제 SSH 에이전트 프로토콜 메시지는 쓰지 않는다.

#include "ssh_agent_framer.h"

#include <arpa/inet.h>
#include <errno.h>
#include <pthread.h>
#include <signal.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/socket.h>
#include <unistd.h>

#define DEMO_MAX_RECORDED_FRAMES 8u
#define DEMO_MAX_RECORDED_TEXT 64u

typedef struct {
    char frames[DEMO_MAX_RECORDED_FRAMES][DEMO_MAX_RECORDED_TEXT];
    size_t frame_count;
    int oversized_rejected;
} DemoServerReport;

/* ------------------------------------------------------------------ buggy */
/* One read() == one message. */
static void buggy_serve(int server_fd, DemoServerReport *report)
{
    unsigned char read_buffer[1024];

    for (;;) {
        ssize_t bytes_read = ssh_agent_read_eintr(server_fd, read_buffer, sizeof(read_buffer));  // ---- 1
        if (bytes_read <= 0) {
            return;
        }
        if (bytes_read <= (ssize_t)SSH_AGENT_HEADER_LEN) {  // ---- 2
            printf("      x parse failed (read only %zd bytes) -> close\n", bytes_read);
            return;
        }
        uint32_t network_length = 0;
        memcpy(&network_length, read_buffer, SSH_AGENT_HEADER_LEN);
        uint32_t declared_length = ntohl(network_length);
        size_t available_body = (size_t)bytes_read - SSH_AGENT_HEADER_LEN;
        size_t displayed_length = available_body < declared_length ? available_body : declared_length;  // ---- 3
        printf("      %.*s%s\n", (int)displayed_length, (char *)read_buffer + SSH_AGENT_HEADER_LEN,
               displayed_length < declared_length ? "  (truncated)" : "");
        if (report->frame_count < DEMO_MAX_RECORDED_FRAMES) {
            size_t copy_len = displayed_length < (DEMO_MAX_RECORDED_TEXT - 1u)
                                  ? displayed_length
                                  : (DEMO_MAX_RECORDED_TEXT - 1u);
            memcpy(report->frames[report->frame_count], read_buffer + SSH_AGENT_HEADER_LEN, copy_len);
            report->frames[report->frame_count][copy_len] = '\0';
            report->frame_count++;
        }
    }
}

/* ------------------------------------------------------------------ fixed */
/* Accumulate, extract every complete message, keep the remainder. */
static int record_fixed_frame(
    const unsigned char *frame_bytes,
    size_t frame_total_length,
    const unsigned char *payload_bytes,
    size_t payload_length,
    void *user_context
)
{
    (void)frame_bytes;
    (void)frame_total_length;
    DemoServerReport *report = (DemoServerReport *)user_context;
    printf("      %.*s\n", (int)payload_length, (const char *)payload_bytes);
    if (report->frame_count < DEMO_MAX_RECORDED_FRAMES) {
        size_t copy_len = payload_length < (DEMO_MAX_RECORDED_TEXT - 1u)
                              ? payload_length
                              : (DEMO_MAX_RECORDED_TEXT - 1u);
        memcpy(report->frames[report->frame_count], payload_bytes, copy_len);
        report->frames[report->frame_count][copy_len] = '\0';
        report->frame_count++;
    }
    return 0;
}

static void fixed_serve(int server_fd, DemoServerReport *report)
{
    SshAgentFramer framer;
    if (ssh_agent_framer_init(&framer) != 0) {
        return;
    }
    unsigned char chunk_buffer[4096];

    for (;;) {
        ssize_t bytes_read = ssh_agent_read_eintr(server_fd, chunk_buffer, sizeof(chunk_buffer));  // ---- 4
        if (bytes_read <= 0) {
            break;
        }
        SshAgentFramerStatus status = ssh_agent_framer_feed(  // ---- 5
            &framer,
            chunk_buffer,
            (size_t)bytes_read,
            record_fixed_frame,
            report
        );
        if (status == SSH_AGENT_FRAMER_ERR_OVERSIZED) {  // ---- 6
            printf("      x length exceeds cap -> close\n");
            report->oversized_rejected = 1;
            break;
        }
        if (status != SSH_AGENT_FRAMER_OK) {
            break;
        }
    }
    ssh_agent_framer_destroy(&framer);
}

/* ---------------------------------------------------------------- client */
typedef enum {
    PATTERN_SPLIT_HEADER = 0,
    PATTERN_SPLIT_BODY = 1,
    PATTERN_TWO_AT_ONCE = 2,
    PATTERN_HUGE_LENGTH = 3
} DemoPattern;

static void client_send(int client_fd, DemoPattern pattern)
{
    unsigned char single_frame[64];
    unsigned char combined_frames[128];
    size_t single_length = 0;
    const char *sign_request = "SIGN_REQUEST";

    if (ssh_agent_encode_frame(
            single_frame,
            sizeof(single_frame),
            (const unsigned char *)sign_request,
            strlen(sign_request),
            &single_length) != 0) {
        fprintf(stderr, "frame encoding buffer overflow\n");
        exit(EXIT_FAILURE);
    }

    switch (pattern) {
    case PATTERN_SPLIT_HEADER:
        ssh_agent_write_all(client_fd, single_frame, SSH_AGENT_HEADER_LEN);  // ---- 7
        ssh_agent_sleep_millis(30u);
        ssh_agent_write_all(
            client_fd,
            single_frame + SSH_AGENT_HEADER_LEN,
            single_length - SSH_AGENT_HEADER_LEN
        );
        break;
    case PATTERN_SPLIT_BODY:
        ssh_agent_write_all(client_fd, single_frame, 8u);
        ssh_agent_sleep_millis(30u);
        ssh_agent_write_all(client_fd, single_frame + 8u, single_length - 8u);
        break;
    case PATTERN_TWO_AT_ONCE: {
        const char *list_keys = "LIST_KEYS";
        size_t first_length = 0;
        size_t second_length = 0;
        if (ssh_agent_encode_frame(
                combined_frames,
                sizeof(combined_frames),
                (const unsigned char *)list_keys,
                strlen(list_keys),
                &first_length) != 0 ||
            ssh_agent_encode_frame(
                combined_frames + first_length,
                sizeof(combined_frames) - first_length,
                (const unsigned char *)sign_request,
                strlen(sign_request),
                &second_length) != 0) {
            fprintf(stderr, "combined frame encoding buffer overflow\n");
            exit(EXIT_FAILURE);
        }
        ssh_agent_write_all(client_fd, combined_frames, first_length + second_length);
        break;
    }
    case PATTERN_HUGE_LENGTH: {
        uint32_t bogus_length = htonl(0x7fffffffu);
        unsigned char raw_header[4];
        memcpy(raw_header, &bogus_length, sizeof(raw_header));
        ssh_agent_write_all(client_fd, raw_header, sizeof(raw_header));
        break;
    }
    }
}

/* ------------------------------------------------------------------- run */
typedef struct {
    int server_fd;
    void (*serve_function)(int, DemoServerReport *);
    DemoServerReport *report;
} ServerThreadArg;

static void *server_thread_entry(void *raw_arg)
{
    ServerThreadArg *thread_arg = (ServerThreadArg *)raw_arg;
    thread_arg->serve_function(thread_arg->server_fd, thread_arg->report);
    close(thread_arg->server_fd);
    return NULL;
}

static DemoServerReport run_single_pattern(
    const char *label,
    void (*serve_function)(int, DemoServerReport *),
    DemoPattern pattern
)
{
    int socket_fds[2] = { -1, -1 };
    if (socketpair(AF_UNIX, SOCK_STREAM, 0, socket_fds) != 0) {
        perror("socketpair");
        exit(EXIT_FAILURE);
    }

    printf("    %s\n", label);
    fflush(stdout);

    DemoServerReport report;
    memset(&report, 0, sizeof(report));

    ServerThreadArg thread_arg;
    thread_arg.server_fd = socket_fds[0];
    thread_arg.serve_function = serve_function;
    thread_arg.report = &report;

    pthread_t server_thread;
    if (pthread_create(&server_thread, NULL, server_thread_entry, &thread_arg) != 0) {
        perror("pthread_create");
        close(socket_fds[0]);
        close(socket_fds[1]);
        exit(EXIT_FAILURE);
    }

    client_send(socket_fds[1], pattern);
    ssh_agent_sleep_millis(50u);
    shutdown(socket_fds[1], SHUT_WR);
    pthread_join(server_thread, NULL);
    close(socket_fds[1]);
    fflush(stdout);
    return report;
}

static int verify_fixed_report(DemoPattern pattern, const DemoServerReport *report)
{
    switch (pattern) {
    case PATTERN_SPLIT_HEADER:
    case PATTERN_SPLIT_BODY:
        return report->frame_count == 1u && strcmp(report->frames[0], "SIGN_REQUEST") == 0;
    case PATTERN_TWO_AT_ONCE:
        return report->frame_count == 2u &&
               strcmp(report->frames[0], "LIST_KEYS") == 0 &&
               strcmp(report->frames[1], "SIGN_REQUEST") == 0;
    case PATTERN_HUGE_LENGTH:
        return report->frame_count == 0u && report->oversized_rejected == 1;
    }
    return 0;
}

int main(void)
{
    signal(SIGPIPE, SIG_IGN);
    const char *pattern_names[] = {
        "A. length | 30 ms | body   (ssh-keygen pattern)",
        "B. length + 4 body bytes | 30 ms | rest",
        "C. two messages in one write",
        "D. length 0x7fffffff, no body",
    };

    int all_fixed_checks_passed = 1;
    for (int pattern_index = 0; pattern_index < 4; pattern_index++) {
        DemoPattern pattern = (DemoPattern)pattern_index;
        printf("\n%s\n", pattern_names[pattern_index]);
        (void)run_single_pattern("buggy:", buggy_serve, pattern);
        DemoServerReport fixed_report = run_single_pattern("fixed:", fixed_serve, pattern);
        if (!verify_fixed_report(pattern, &fixed_report)) {
            fprintf(stderr, "fixed_serve assertion failed for pattern %d\n", pattern_index);
            all_fixed_checks_passed = 0;
        }
    }
    return all_fixed_checks_passed ? EXIT_SUCCESS : EXIT_FAILURE;
}


// ======== 노트 ========
// 1 read() 한 번을 메시지 하나로 본다
//   설명: 소켓은 바이트 스트림이라 read가 돌려주는 크기는 메시지 경계와 무관하다. 이 서버는 한 번의 read가 곧 완성된 메시지라고 가정하는데, 이것이 short read 결함의 뿌리다 (Secretive 4.0.0의 동작).
//   관련: troubleshooting-1.md, secretive_repro.py
//   개념: short read, 바이트 스트림
// 2 4바이트 이하면 파싱 실패로 끊는다
//   설명: Secretive의 data.count > 4 검사(아니면 .invalidData)를 흉내 낸다. 길이만 먼저 도착한 패턴 A에서 여기에 걸려 응답 없이 연결을 닫는다.
// 3 도착한 만큼만 자른다
//   설명: 선언된 길이보다 적게 도착하면 도착한 바이트만 본문으로 취급해 "(truncated)"로 표시하고, 뒤에 이어진 두 번째 메시지는 버린다.
// 4 EINTR 안전 읽기로 임의 청크를 수신한다
//   설명: 시그널 인터럽트(EINTR) 시 즉시 실패하지 않고 재시도해 수신한 바이트를 공유 ssh_agent_framer로 전달한다.
//   관련: ssh_agent_framer.c
// 5 누적 버퍼에서 완성된 메시지를 모두 꺼내고 잔여 바이트를 보존한다
//   설명: ssh_agent_framer_feed가 힙 버퍼에 바이트를 누적해 4 + len이 모인 메시지를 모두 추출하고 미완성 조각은 memmove로 보존한다.
// 6 길이 상한 검사 (256KiB)
//   설명: OpenSSH AGENT_MAX_LEN과 같은 256KiB 상한을 넘는 길이는 SSH_AGENT_FRAMER_ERR_OVERSIZED로 거부하고 연결을 닫는다.
//   개념: 입력 검증, 상한
// 7 길이를 따로 쓰고 nanosleep으로 간격을 둔다
//   설명: ssh-keygen처럼 길이 4바이트만 먼저 쓰고 간격 뒤 본문을 쓴다. 폐기된 usleep 대신 POSIX nanosleep을 사용한다.
