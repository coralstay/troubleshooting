---
id: DRAFT-1
title: 'troubleshooting-1: 이슈 댓글 초안이며 아직 올리지 않았음을 밝힌다'
status: Draft
assignee: []
created_date: '2026-11-29T08:58:00Z'
updated_date: '2026-11-29T08:59:00Z'
labels:
  - docs
dependencies: []
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
## 배경
troubleshooting-1.md 첫 인용문은 "이 문서는 #577 댓글로 쓰였다(written as a comment)"라고 적혀 있지만, 업스트림 게시는 보류 중이다(post later). 작업 트리에 "drafted as a comment for that issue (not posted)" 로 고친 한 줄이 2026-11-06 부터 커밋되지 않은 채 있었다(2026-11-29 건강 점검에서 발견). 유저: "모두 반영", "저장소마다 카드를 한장씩 만드는 규칙을 고정해".

## 범위
troubleshooting-1.md 의 그 한 줄만 커밋한다. 업스트림 게시는 하지 않는다.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 troubleshooting-1.md 첫 인용문이 'drafted as a comment for that issue (not posted)' 로 미게시임을 밝히고, 다른 줄은 바뀌지 않는다
<!-- AC:END -->

## Definition of Done
<!-- DOD:BEGIN -->
- [ ] #1 [수동 검증] git show --stat 으로 바뀐 파일이 troubleshooting-1.md 한 줄(1 insertion, 1 deletion)뿐임을 Notes 에 첨부
<!-- DOD:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
### Subjective
유저(2026-11-29): 건강 점검에서 찾은 커밋 안 된 변경을 모두 반영, 저장소마다 카드 한 장.
### Objective
작업 트리 diff 는 troubleshooting-1.md 1줄(1+/1-), mtime 2026-11-06. 업스트림 게시는 보류(post later).
### Assessment
문서 한 줄 수정이라 테스트 대상 코드가 없다. 범위를 그 한 줄로 고정한다.
### Plan
1. task 브랜치에서 그 한 줄만 커밋.
2. git show --stat 을 Notes 에 첨부 → Done → PR.
<!-- SECTION:PLAN:END -->
