// ---
// title: reassemble_relay
// description: 분할 도착하는 SSH 에이전트 소켓 바이트를 완전한 프레임 단위로 재조립해 대상 에이전트로 전달하는 C 중계 바이너리
// authors: [coralstay, ai-antigravity]
// license: AGPL-3.0-only
// status: draft
// created_date: '2026-12-23'
// updated_date: '2026-12-23'
// ---
// [왜] secretive_repro.py에 내장돼 있던 C 중계 문자열은 connect() 실패 시 agent FD 누수, pthread_create 실패 시 UB, macOS 512KiB 보조 스레드 스택 압박, sun_path 절삭 결함이 있어 독립 안전 바이너리로 분리해야 한다.
// [동작] ssh_agent_framer ADT와 힙 버퍼를 사용해 클라이언트 요청 프레임을 재조립한 뒤 단일 write로 대상 에이전트에 전달하고, 에이전트 응답은 대칭 SHUT_WR로 손실 없이 역전달한다.
// [확인] tests/test_troubleshooting_1.py가 ASan/UBSan/TSan·32-클라이언트 동시성·RLIMIT_NOFILE FD 누수·OpenSSH ssh-agent 대조군 테스트로 검증한다.
// [한계] Secretive 패치가 아닌 수신 측 프레이밍 효과를 증명하는 테스트 하네스이다.

#include "ssh_agent_framer.h"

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

#define REPLY_CHUNK_BYTES 65536u
#define READ_CHUNK_BYTES 16384u

static volatile sig_atomic_t g_stop_requested = 0;
static const char *g_agent_socket_path = NULL;

static void handle_stop_signal(int signal_number)
{
    (void)signal_number;
    g_stop_requested = 1;
}

typedef struct {
    int client_fd;
    int agent_fd;
} SocketPairContext;

static int forward_complete_frame(
    const unsigned char *frame_bytes,
    size_t frame_total_length,
    const unsigned char *payload_bytes,
    size_t payload_length,
    void *user_context
)
{
    (void)payload_bytes;
    (void)payload_length;
    const int *agent_fd_pointer = (const int *)user_context;
    return ssh_agent_write_all(*agent_fd_pointer, frame_bytes, frame_total_length);
}

static void *relay_agent_to_client(void *raw_context)
{
    SocketPairContext *pair_context = (SocketPairContext *)raw_context;
    unsigned char *reply_buffer = (unsigned char *)malloc(REPLY_CHUNK_BYTES);
    if (reply_buffer != NULL) {
        for (;;) {
            ssize_t bytes_read = ssh_agent_read_eintr(
                pair_context->agent_fd,
                reply_buffer,
                REPLY_CHUNK_BYTES
            );
            if (bytes_read <= 0) {
                break;
            }
            if (ssh_agent_write_all(pair_context->client_fd, reply_buffer, (size_t)bytes_read) != 0) {
                break;
            }
        }
        free(reply_buffer);
    }
    shutdown(pair_context->client_fd, SHUT_WR);
    return NULL;
}

static void relay_client_to_agent(int client_fd, int agent_fd)
{
    SshAgentFramer framer;
    if (ssh_agent_framer_init(&framer) != 0) {
        return;
    }
    unsigned char *read_buffer = (unsigned char *)malloc(READ_CHUNK_BYTES);
    if (read_buffer == NULL) {
        ssh_agent_framer_destroy(&framer);
        return;
    }

    for (;;) {
        ssize_t bytes_read = ssh_agent_read_eintr(client_fd, read_buffer, READ_CHUNK_BYTES);
        if (bytes_read <= 0) {
            break;
        }
        SshAgentFramerStatus feed_status = ssh_agent_framer_feed(
            &framer,
            read_buffer,
            (size_t)bytes_read,
            forward_complete_frame,
            &agent_fd
        );
        if (feed_status != SSH_AGENT_FRAMER_OK) {
            break;
        }
    }

    free(read_buffer);
    ssh_agent_framer_destroy(&framer);
}

static void *serve_client_connection(void *raw_client_fd)
{
    int client_fd = (int)(intptr_t)raw_client_fd;
    struct sockaddr_un agent_address;
    if (ssh_agent_fill_sockaddr_un(g_agent_socket_path, &agent_address) != 0) {
        close(client_fd);
        return NULL;
    }

    int agent_fd = socket(AF_UNIX, SOCK_STREAM, 0);
    if (agent_fd < 0) {
        close(client_fd);
        return NULL;
    }
    if (connect(agent_fd, (struct sockaddr *)&agent_address, sizeof(agent_address)) < 0) {
        close(agent_fd);
        close(client_fd);
        return NULL;
    }

    SocketPairContext pair_context;
    pair_context.client_fd = client_fd;
    pair_context.agent_fd = agent_fd;

    pthread_t reply_thread;
    int reply_thread_created = (pthread_create(&reply_thread, NULL, relay_agent_to_client, &pair_context) == 0);
    if (!reply_thread_created) {
        close(agent_fd);
        close(client_fd);
        return NULL;
    }

    relay_client_to_agent(client_fd, agent_fd);
    shutdown(agent_fd, SHUT_WR);
    pthread_join(reply_thread, NULL);
    close(agent_fd);
    close(client_fd);
    return NULL;
}

int main(int argc, char *argv[])
{
    if (argc != 3) {
        fprintf(stderr, "usage: %s <listen_socket> <agent_socket>\n", argv[0]);
        return 2;
    }

    signal(SIGPIPE, SIG_IGN);
    struct sigaction stop_action;
    memset(&stop_action, 0, sizeof(stop_action));
    stop_action.sa_handler = handle_stop_signal;
    sigaction(SIGTERM, &stop_action, NULL);
    sigaction(SIGINT, &stop_action, NULL);

    const char *listen_socket_path = argv[1];
    g_agent_socket_path = argv[2];

    struct sockaddr_un listen_address;
    if (ssh_agent_fill_sockaddr_un(listen_socket_path, &listen_address) != 0) {
        fprintf(stderr, "listen socket path exceeds sun_path limit: %s\n", listen_socket_path);
        return 2;
    }
    struct sockaddr_un agent_address_check;
    if (ssh_agent_fill_sockaddr_un(g_agent_socket_path, &agent_address_check) != 0) {
        fprintf(stderr, "agent socket path exceeds sun_path limit: %s\n", g_agent_socket_path);
        return 2;
    }

    unlink(listen_socket_path);
    int listen_fd = socket(AF_UNIX, SOCK_STREAM, 0);
    if (listen_fd < 0) {
        perror("socket");
        return 1;
    }
    if (bind(listen_fd, (struct sockaddr *)&listen_address, sizeof(listen_address)) < 0 ||
        listen(listen_fd, 64) < 0) {
        perror("listen");
        close(listen_fd);
        return 1;
    }

    while (!g_stop_requested) {
        int client_fd = accept(listen_fd, NULL, NULL);
        if (client_fd < 0) {
            if (errno == EINTR) {
                continue;
            }
            if (g_stop_requested) {
                break;
            }
            perror("accept");
            break;
        }
        pthread_t client_thread;
        if (pthread_create(&client_thread, NULL, serve_client_connection, (void *)(intptr_t)client_fd) == 0) {
            pthread_detach(client_thread);
        } else {
            close(client_fd);
        }
    }

    close(listen_fd);
    unlink(listen_socket_path);
    return 0;
}
