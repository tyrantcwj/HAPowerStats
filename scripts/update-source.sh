#!/usr/bin/env sh
set -eu

repo_root=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
cd "$repo_root"

if [ ! -d .git ]; then
    echo "当前目录不是 Git 克隆的 HAPowerStats 仓库，无法执行源码更新。" >&2
    exit 1
fi

branch=$(git branch --show-current)
if [ -z "$branch" ]; then
    echo "当前 Git 仓库不在分支上，请先切换到要更新的分支。" >&2
    exit 1
fi

before=$(git rev-parse HEAD)
git fetch --prune origin
git pull --ff-only origin "$branch"
after=$(git rev-parse HEAD)
docker compose up -d --build --remove-orphans
docker compose ps
echo "更新完成：$before -> $after"
