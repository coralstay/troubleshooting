---
id: DRAFT-2
title: >-
  주석 4절 적용: troubleshooting-1 재현 코드 2개에 [왜] [동작] [확인] [한계] (source-header
  decision-1)
status: Draft
assignee: []
created_date: '2026-12-04T06:38:00Z'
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
