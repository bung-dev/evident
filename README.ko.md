<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/images/wordmark-dark.svg">
    <img src="docs/images/wordmark-light.svg" alt="Evident" width="440">
  </picture>
</p>

<h3 align="center">에이전트가 "테스트 통과했습니다"라고 말합니다. Evident는 그것을 증명하게 합니다.</h3>

<p align="center">AI 코딩 에이전트와 테스트 주도로 개발하기 위한 Claude Code 플러그인입니다.<br>
스크립트가 테스트를 돌리고, 구현 담당이 테스트를 못 고치게 잠그고, 결과를 커밋에 묶습니다. Claude와 Codex를 함께 씁니다.</p>

<p align="center"><a href="README.md">English</a> · 한국어</p>

<p align="center">
  <a href="#설치">설치</a> ·
  <a href="#설치-없이-돌려-보기">돌려 보기</a> ·
  <a href="#무엇을-잡아내나">무엇을 잡아내나</a> ·
  <a href="#동작-방식">동작 방식</a> ·
  <a href="#현재-상태">현재 상태</a>
</p>

Evident는 에이전트와 함께 실제 서비스를 만들 때 쓰는 Claude Code 플러그인입니다. 생각은 하나입니다. **에이전트가 "테스트가 통과했다"고 말하는 것은 증거가 아닙니다. 스크립트가 쓴 파일이 증거입니다.** 테스트가 먼저 실패했는지, 테스트를 건드리지 않았는지, 검사가 *이 커밋*에서 통과했는지를 에이전트의 보고가 아니라 작은 Python 스크립트가 확인합니다.

<p align="center">
  <img src="docs/images/demo.svg" alt="네 가지 검사, 실제 스크립트 출력" width="920">
</p>

<p align="center"><sub><code>python examples/demo.py</code>의 출력을 줄인 것입니다. 꾸민 화면이 아니며, <a href="#설치-없이-돌려-보기">직접 돌려 볼 수 있습니다</a>.</sub></p>

## 설치

Claude Code에서 실행합니다.

```
/plugin install evident --marketplace bung-dev/evident
```

그다음 쓰려는 프로젝트에서 한 번 실행합니다.

```
/evident:init
```

이것으로 끝입니다. `/evident:init`은 저장소를 읽어 설정 초안(테스트·빌드 명령, 보호 경로)을 만들고, 검사 스크립트를 `.claude/evident/`에 복사하고, `CLAUDE.md`에 짧은 문단을 넣습니다. 바꾸기 전에 무엇을 바꿀지 먼저 보여 줍니다.

이제 하려는 일을 요청합니다.

```
/evident:change 주문 화면에 CSV 내보내기를 추가해줘
```

Claude가 작업 크기를 판정하고, 코드를 조사하고, 사람이 정할 것만 물은 뒤 명세를 씁니다. 작은 수정은 여기서 끝납니다. 기능이면 명세를 승인한 뒤 새 세션에서 이어 갑니다.

```
/evident:build changes/<id>
/evident:finish changes/<id>
```

## 설치 없이 돌려 보기

검사가 동작하는 모습은 Claude Code 없이도 볼 수 있습니다. 아래 명령은 임시 폴더에 저장소를 만들고, 위 그림의 네 가지 상황을 실제 스크립트로 재현한 뒤 저장소를 지웁니다. Python과 git만 있으면 됩니다.

```bash
git clone https://github.com/bung-dev/evident evident
python evident/examples/demo.py
```

## 무엇을 잡아내나

| 에이전트의 말 | 실제로는 | Evident가 하는 일 |
|---|---|---|
| "실패하는 테스트를 먼저 썼습니다." | 테스트가 이미 통과하거나, 실행된 적이 없습니다. | `impl_check.py start --red`가 테스트를 직접 돌립니다. 통과하거나 명령이 실행되지 않았으면 구현을 시작하지 않습니다. |
| "이제 테스트가 통과합니다." | 구현 담당이 테스트를 고쳤습니다. | 테스트는 보호 경로입니다. hook이 수정을 막고, 그래도 바뀌었으면 `impl_check.py end`가 실패합니다. |
| "검사가 모두 통과했습니다." | 세 커밋 전에 통과했거나, 커밋하지 않은 변경이 있습니다. | `check.py --verify`는 마지막 전체 검사가 지금 HEAD에서, 깨끗한 작업 트리에서, 같은 설정으로 돌았을 때만 통과합니다. |
| "리뷰했습니다." | 리뷰어가 구현 대화를 같이 봤거나, diff의 3분의 1만 읽었습니다. | 읽기 전용 리뷰어가 대화 없이 파일만 받고, 읽은 diff 조각을 모두 적어야 합니다. 일부만 읽은 리뷰는 통과가 아닙니다. |
| "커밋하고 push까지 했습니다." | 그 일은 직접 하고 싶었습니다. | 그런 git 명령을 `git_block`에 적어 두면 hook이 메인 세션과 서브에이전트 모두를 막습니다. |

## 동작 방식

![전체 구조](docs/images/architecture.ko.svg)

명령은 다섯 개입니다. 명세, 결정, 병합은 사람이 합니다.

| 명령 | 하는 일 |
|---|---|
| `/evident:init` | 프로젝트에서 처음 한 번 하는 설정입니다. 플러그인을 업데이트한 뒤 다시 실행하면 스크립트를 갱신합니다. |
| `/evident:change <요청>` | 작업 크기를 정하고, 코드를 조사하고, 사람이 정할 것을 묻고, `changes/<id>/spec.md`를 씁니다. 작은 수정은 여기서 끝납니다. |
| `/evident:build changes/<id>` | 조각마다 반복합니다. 실패하는 테스트 커밋 → 구현 담당이 코드 작성 → 구현 검사 → diff 확인 → 커밋. |
| `/evident:finish changes/<id>` | 전체 검사, 독립 리뷰, 앱 실제 실행, 병합 기록 초안. 병합은 사람이 합니다. |
| `/evident:service <설명>` | 새 서비스를 처음부터 만듭니다. 제품 방향, 기술 결정, 검사가 붙은 최소 뼈대, 로드맵. |

기능 하나가 요청에서 병합까지 가는 순서입니다.

![S 트랙 순서](docs/images/s-track.ko.svg)

### 트랙

먼저 크기를 정해서, 작은 일은 작게 끝냅니다.

| 트랙 | 언제 | 입력 |
|---|---|---|
| **Q** 빠른 수정 | 설정, 문서, 잡일, 원인이 분명한 버그 | `/evident:change <요청>` → 병합 |
| **S** 일반 기능 | 새 기능, 화면 흐름·API·데이터 형식 변경 | `/evident:change` → (새 세션) `/evident:build` → `/evident:finish` |
| **E** 탐색 | 디자인, 방향이 정해지지 않은 기능 | `/evident:change` → 시안 선택 → S로 이어감 |
| **N** 새 서비스 | 새 저장소, 검사 명령이 없는 저장소 | `/evident:service <설명>` → 로드맵 → 항목마다 S |

## 왜 만들었나

- **에이전트는 자기 숙제를 자기가 채점합니다.** "테스트 결과를 정직하게 말하라"는 프롬프트는 부탁이지 검사가 아닙니다. Evident는 그 주장을 스크립트가 쓴 파일로 옮깁니다.
- **만든 쪽이 심판을 보면 안 됩니다.** 테스트를 쓴 세션은 구현하지 않습니다. 구현 담당은 테스트를 고치거나 커밋할 수 없습니다. 리뷰어는 구현 대화를 보지 못합니다.
- **증거는 커밋에 묶입니다.** 예전 커밋에서 통과한 검사는 지금 병합할 커밋에 대해 아무것도 말해 주지 않습니다.
- **일부러 단순합니다.** 표준 라이브러리만 쓰는 Python과 저장소 안의 평범한 파일입니다. CI에서도, 플러그인을 설치하지 않은 팀원도 같은 검사를 돌립니다.

## 이런 분께 맞습니다

**잘 맞는 경우**: Claude Code로 계속 운영할 서비스를 만드는 분. 결제, 권한, 데이터 변환, 외부 연동처럼 틀리면 비용이 큰 변경이 있고, "테스트가 모두 통과했습니다"라는 말을 믿었다가 아니었던 경험이 있는 분.

**맞지 않는 경우**: 한 번 쓰고 버릴 스크립트, 지울 시안, git 저장소가 없는 작업, 명령으로 맞고 틀림을 확인할 수 없는 작업. Evident는 단계를 더합니다. 잘못된 병합의 비용이 클 때만 그 값을 합니다.

## 접근 방식 비교

특정 프로젝트가 아니라 접근 방식의 비교입니다. Evident는 명세 먼저, 작은 조각, 테스트 주도 개발을 다른 방식들에서 가져왔습니다.

| | Claude Code만 | 프롬프트만 쓰는 워크플로우 (스킬, CLAUDE.md 규칙) | Evident |
|---|---|---|---|
| 테스트 통과를 누가 말하나 | 에이전트 | 에이전트 | 스크립트가 커밋에 묶인 파일로 |
| "실패하는 테스트 먼저" | 확인하지 않음 | 지시 | 스크립트가 테스트를 돌리고, 통과하면 시작하지 않음 |
| 구현 담당이 테스트를 고침 | 가능 | 하지 말라고 지시 | hook이 막고, 사후 검사도 실패 |
| 리뷰 | 같은 대화 | 같은 대화인 경우가 많음 | 파일만 받는 읽기 전용 서브에이전트 |
| 에이전트 없이도 도는가 | 해당 없음 | 아니오 | 예. 저장소 안의 평범한 Python |

## 필요한 것

- 테스트나 빌드 명령이 있는 git 저장소. 없으면 `/evident:service`가 그 기반부터 만듭니다
- Claude Code 2.1.292 이상
- Python 3.10 이상(`python` 또는 `python3`). 프로젝트 언어는 무엇이든 됩니다. Python은 스크립트를 돌리는 데만 씁니다
- Windows에서는 Git for Windows. hook이 bash로 실행됩니다
- Codex CLI는 Codex를 구현 담당으로 쓸 때만 필요합니다

## 현재 상태

믿고 쓰기 전에 알아야 할 것을 그대로 적습니다.

- **스크립트 테스트**: 회귀 테스트 81개가 CI에서 Windows, macOS, Linux와 Python 3.10, 3.12 조합으로 통과합니다(첫 통과 2026-12-15). 같은 작업에서 데모도 함께 돕니다. 한글 경로 테스트 하나는 콘솔이 한글을 표시하지 못하는 환경에서 건너뛰며, 한국어 Windows에서는 통과합니다.
- **실제 세션에서 확인한 것**(Claude Code 2.1.345, 임시 저장소에 `--plugin-dir`로 불러옴, 비대화형): 플러그인 검증 통과, 메인 세션의 `git -C . push` 차단, 구현 담당 서브에이전트의 `git commit` 차단(커밋이 생기지 않음. 이름을 바꾸기 전 빌드에서 관찰했고, 바꾼 뒤에는 hook에 같은 입력을 직접 넣어 다시 확인), `/evident:init` 실행.
- **GitHub에서 설치**: `bung-dev/evident` 마켓플레이스에서 `claude plugin install evident@evident`로 현재 커밋이 설치되는 것을 확인했습니다(2026-12-15, 저장소가 비공개인 상태).
- **아직 하지 않은 것**: 대화형 세션, `/evident:change` → `/evident:build` → `/evident:finish` 전체 실행.
- **알려진 한계**: hook은 스크립트 안에서 부른 git이나 셸 리다이렉션으로 바꾼 파일을 보지 못합니다. 그래서 `impl_check.py end`가 구현 전후의 저장소를 비교해 최종 판정을 합니다.

설정 항목, 모델과 effort, FAQ, 문제 해결은 [영어 README](README.md)에 있습니다.

## 알리기

Evident가 무언가를 잡아 줬다면, 별 하나가 다른 사람이 이 저장소를 찾는 데 도움이 됩니다.

<p>
  <a href="https://github.com/bung-dev/evident/stargazers"><img src="https://img.shields.io/badge/Star_on_GitHub-181717?logo=github&amp;logoColor=white" alt="GitHub에서 별 주기"></a>
  <a href="https://twitter.com/intent/tweet?text=Your%20coding%20agent%20says%20the%20tests%20pass.%20Evident%20makes%20it%20prove%20it.&amp;url=https%3A%2F%2Fgithub.com%2Fbung-dev%2Fevident"><img src="https://img.shields.io/badge/Share_on_X-000000?logo=x&amp;logoColor=white" alt="X에 공유"></a>
  <a href="https://www.reddit.com/submit?url=https%3A%2F%2Fgithub.com%2Fbung-dev%2Fevident&amp;title=Your%20coding%20agent%20says%20the%20tests%20pass.%20Evident%20makes%20it%20prove%20it."><img src="https://img.shields.io/badge/Share_on_Reddit-FF4500?logo=reddit&amp;logoColor=white" alt="Reddit에 공유"></a>
  <a href="https://news.ycombinator.com/submitlink?u=https%3A%2F%2Fgithub.com%2Fbung-dev%2Fevident&amp;t=Your%20coding%20agent%20says%20the%20tests%20pass.%20Evident%20makes%20it%20prove%20it."><img src="https://img.shields.io/badge/Share_on_Hacker_News-F0652F?logo=ycombinator&amp;logoColor=white" alt="Hacker News에 공유"></a>
  <a href="https://www.linkedin.com/sharing/share-offsite/?url=https%3A%2F%2Fgithub.com%2Fbung-dev%2Fevident"><img src="https://img.shields.io/badge/Share_on_LinkedIn-0A66C2" alt="LinkedIn에 공유"></a>
</p>

<sub><b>토픽:</b> <a href="https://github.com/topics/claude-code">claude-code</a> · <a href="https://github.com/topics/claude-code-plugin">claude-code-plugin</a> · <a href="https://github.com/topics/claude-code-plugins">claude-code-plugins</a> · <a href="https://github.com/topics/claude-code-skills">claude-code-skills</a> · <a href="https://github.com/topics/claude-skills">claude-skills</a> · <a href="https://github.com/topics/claude-code-hooks">claude-code-hooks</a> · <a href="https://github.com/topics/agent-skills">agent-skills</a> · <a href="https://github.com/topics/ai-agents">ai-agents</a> · <a href="https://github.com/topics/coding-agents">coding-agents</a> · <a href="https://github.com/topics/agentic-coding">agentic-coding</a> · <a href="https://github.com/topics/ai-coding">ai-coding</a> · <a href="https://github.com/topics/vibe-coding">vibe-coding</a> · <a href="https://github.com/topics/claude">claude</a> · <a href="https://github.com/topics/anthropic">anthropic</a> · <a href="https://github.com/topics/codex">codex</a> · <a href="https://github.com/topics/tdd">tdd</a> · <a href="https://github.com/topics/test-driven-development">test-driven-development</a> · <a href="https://github.com/topics/spec-driven-development">spec-driven-development</a> · <a href="https://github.com/topics/code-review">code-review</a> · <a href="https://github.com/topics/developer-tools">developer-tools</a></sub>

## 라이선스

[MIT](LICENSE)
