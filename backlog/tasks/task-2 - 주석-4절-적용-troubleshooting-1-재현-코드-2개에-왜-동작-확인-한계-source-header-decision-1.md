---
id: TASK-2
title: >-
  주석 4절 적용: troubleshooting-1 재현 코드 2개에 [왜] [동작] [확인] [한계] (source-header
  decision-1)
status: In Progress
assignee: []
created_date: '2026-12-04T06:38:00Z'
updated_date: '2026-12-08T09:15:00Z'
labels:
  - docs
  - format
dependencies: []
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
## 배경
유저(2026-11-30 · 12-04): 모든 소스 · 테스트 파일에 네 가지(왜 · 동작 · 확인 · 한계)를 주석으로, 저장소마다 카드 한 장. 규칙: source-header decision-1 · TASK-44. 단계 B 의 troubleshooting.
2026-12-04 이 저장소 source-header lint: Q001 2(troubleshooting-1/secretive_repro.py · framing_demo.c).

## 비즈니스 규칙
- B1 (AC #1) 4절은 근거가 있는 사실만. 근거가 없으면 '[확인] 미검증 — <이유>'
- B2 (AC #2) 주석만 바꾼다 — 코드 줄은 그대로

## 하지 않는 것
troubleshooting-1.md 한 줄(DRAFT-1, 별도), 동작 변경
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 troubleshooting-1/secretive_repro.py · framing_demo.c 가 헤더 바로 아래 4절을 갖고 'source-header lint --strict' 가 exit 0 이다(B1)
- [ ] #2 주석만 바뀌었다: py 는 ast.dump 동일 · 문법 확인, c 는 주석 · 빈 줄 뺀 줄이 같고 cc -Wall -Wextra 경고 없이 컴파일된다(B2)
<!-- AC:END -->

## Definition of Done
<!-- DOD:BEGIN -->
- [ ] #1 lint --strict · 코드 비교 · 컴파일 출력을 Notes 에 첨부
<!-- DOD:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
### Subjective
유저: 모든 파일에 왜 · 동작 · 확인 · 한계 주석, 저장소마다 카드 한 장(troubleshooting).

### Objective
- lint Q001 2. testCommand · testFirst 없음. 같은 코드의 사본이 upkeep runbooks/secretive-short-read 에 있다(upkeep TASK-10 에서 4절)
- 근거: troubleshooting-1.md(재현 결과), 2026-11-29 건강 점검(cc -Wall 경고 없음 · py 문법 통과)

### Assessment
파일 2개라 바로 4절을 달고 기계 확인한다.

### Plan
1. 4절 작성 → lint --strict · ast · 컴파일 → 커밋 → Notes → Done → PR.
<!-- SECTION:PLAN:END -->
