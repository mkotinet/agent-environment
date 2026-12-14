#!/usr/bin/env bash
set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

echo "=== [Agent Sync] 로컬 지침/스킬/MCP 최신 상태 백업 및 GitHub 푸시 시작 ==="

# 1. 규칙 및 지침 파일 동기화 (단일 마스터 ~/.gemini/config/GEMINI.md 기준 + AGENTS.md 1줄 포인터 유지)
echo ">> [1/5] 전역 코어 지침 및 AGENTS.md 포인터 동기화 중..."
MASTER_RULE="$HOME/.gemini/config/GEMINI.md"
if [ -f "$MASTER_RULE" ]; then
  cp "$MASTER_RULE" "$SCRIPT_DIR/rules/GEMINI.md"
  cp "$MASTER_RULE" "$SCRIPT_DIR/rules/AGENTS.md"
  rm -f "$HOME/Documents/GEMINI.md" "$HOME/Documents/.agents/rules/graphify.md" "$HOME/Documents/AGENTS.md"
  cat << 'EOF' > "$HOME/Documents/AGENTS.md"
# Global Agent Core Guidelines

Follow the master rules at `~/.gemini/config/GEMINI.md`.
EOF
fi
if [ -f "$HOME/Documents/스킬.md" ]; then
  cp "$HOME/Documents/스킬.md" "$SCRIPT_DIR/skills/SKILLS.md" 2>/dev/null || true
fi

# 2. 커스텀 MCP 서버 소스 백업
echo ">> [2/5] 커스텀 MCP 서버 소스코드 동기화 중..."
if [ -d "$HOME/.gemini/mcp-servers/portainer" ]; then
  mkdir -p "$SCRIPT_DIR/mcp/servers/portainer"
  cp "$HOME/.gemini/mcp-servers/portainer/index.js" "$SCRIPT_DIR/mcp/servers/portainer/" 2>/dev/null || true
  cp "$HOME/.gemini/mcp-servers/portainer/package.json" "$SCRIPT_DIR/mcp/servers/portainer/" 2>/dev/null || true
  cp "$HOME/.gemini/mcp-servers/portainer/package-lock.json" "$SCRIPT_DIR/mcp/servers/portainer/" 2>/dev/null || true
fi

if [ -d "$HOME/.gemini/mcp-servers/portainer-ds920" ]; then
  mkdir -p "$SCRIPT_DIR/mcp/servers/portainer-ds920"
  cp "$HOME/.gemini/mcp-servers/portainer-ds920/index.js" "$SCRIPT_DIR/mcp/servers/portainer-ds920/" 2>/dev/null || true
  cp "$HOME/.gemini/mcp-servers/portainer-ds920/package.json" "$SCRIPT_DIR/mcp/servers/portainer-ds920/" 2>/dev/null || true
  cp "$HOME/.gemini/mcp-servers/portainer-ds920/package-lock.json" "$SCRIPT_DIR/mcp/servers/portainer-ds920/" 2>/dev/null || true
fi

# 2-1. 커스텀/선별 에이전트 스킬(markitdown-excel, 온디맨드 지침 스킬 3종, ponytail 2종) 소스 동기화
for CUSTOM_SKILL in markitdown-excel nas-npm-portal-deploy mobile-pwa-ui-standard quiz-gamification-rules ponytail ponytail-debt; do
  if [ -d "$HOME/.agents/skills/$CUSTOM_SKILL" ]; then
    echo "    커스텀 스킬 $CUSTOM_SKILL 동기화 중..."
    mkdir -p "$SCRIPT_DIR/skills/$CUSTOM_SKILL"
    cp -r "$HOME/.agents/skills/$CUSTOM_SKILL/"* "$SCRIPT_DIR/skills/$CUSTOM_SKILL/" 2>/dev/null || true
  fi
done

# 2-2. 전역 커스텀 플러그인(dev-telegram-notifier) 동기화 (시크릿 .env 제외)
if [ -d "$HOME/.gemini/config/plugins/dev-telegram-notifier" ]; then
  echo "    전역 플러그인 dev-telegram-notifier 동기화 중..."
  mkdir -p "$SCRIPT_DIR/plugins/dev-telegram-notifier/scripts"
  cp "$HOME/.gemini/config/plugins/dev-telegram-notifier/plugin.json" "$SCRIPT_DIR/plugins/dev-telegram-notifier/" 2>/dev/null || true
  cp "$HOME/.gemini/config/plugins/dev-telegram-notifier/hooks.json" "$SCRIPT_DIR/plugins/dev-telegram-notifier/" 2>/dev/null || true
  cp "$HOME/.gemini/config/plugins/dev-telegram-notifier/telegram-notify.env.template" "$SCRIPT_DIR/plugins/dev-telegram-notifier/" 2>/dev/null || true
  cp "$HOME/.gemini/config/plugins/dev-telegram-notifier/scripts/notify_hook.py" "$SCRIPT_DIR/plugins/dev-telegram-notifier/scripts/" 2>/dev/null || true
fi

# 3. 설치된 스킬 목록 JSON 덤프
echo ">> [3/5] 전역 설치 스킬 목록 갱신 중..."
npx -y skills ls -g --json > "$SCRIPT_DIR/skills/installed-skills.json" 2>/dev/null || true

# 4. Git 변경점 확인 및 커밋/푸시
echo ">> [4/5] Git 변경 상태 확인 중..."
cd "$SCRIPT_DIR"

if [ -n "$(git status --porcelain)" ]; then
  git add .
  COMMIT_MSG="chore(sync): update agent rules, comprehensive skills guide, and mcp servers ($(date '+%Y-%m-%d %H:%M:%S'))"
  git commit -m "$COMMIT_MSG"
  echo ">> [5/5] GitHub 원격 레포지토리(origin main)로 푸시 중..."
  git push origin main
  echo "=== [Agent Sync] 성공적으로 GitHub에 형상 동기화가 완료되었습니다! ==="
else
  echo ">> [5/5] 변경된 파일이 없어 푸시를 건너뜁니다."
  echo "=== [Agent Sync] 이미 최신 상태입니다. ==="
fi
