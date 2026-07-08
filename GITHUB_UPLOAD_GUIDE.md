# GitHub 上传说明

本文档用于记录本项目已成功上传到 GitHub 的结果、实际操作步骤，以及后续继续提交代码时的标准流程。

## 当前状态

- 本地项目目录：`D:\PythonProject\PythonProject\RAG2\RAG2`
- 远程仓库地址：`https://github.com/lucaswindfloor/RAG.git`
- 默认分支：`main`
- 当前状态：已成功推送到 GitHub，`main` 已跟踪 `origin/main`

## 已完成的操作

实际完成的 Git 初始化与上传流程如下：

```powershell
cd D:\PythonProject\PythonProject\RAG2\RAG2

git init -b main
git add .
git commit -m "Initial commit"
git remote add origin https://github.com/lucaswindfloor/RAG.git
git push -u origin main
```

成功推送后的关键结果：

```powershell
Enumerating objects: 131, done.
Counting objects: 100% (131/131), done.
Compressing objects: 100% (122/122), done.
Writing objects: 100% (131/131), 1.17 MiB | 41.25 MiB/s, done.
Total 131 (delta 15), reused 0 (delta 0), pack-reused 0 (from 0)
remote: Resolving deltas: 100% (15/15), done.
To https://github.com/lucaswindfloor/RAG.git
 * [new branch]      main -> main
branch 'main' set up to track 'origin/main'.
```

## 当前忽略规则

项目根目录 `.gitignore` 当前已忽略以下内容：

```gitignore
.env
.venv/
__pycache__/
*.pyc
chroma_db/
.idea/
.trae/
webapp/node_modules/
webapp/dist/
data/chunks/
```

这意味着以下敏感或运行时文件默认不会进入 Git：

- 本地环境变量文件：`.env`
- Python 缓存：`__pycache__/`、`*.pyc`
- 本地向量库：`chroma_db/`
- 前端依赖与构建产物：`webapp/node_modules/`、`webapp/dist/`
- 部分切块缓存：`data/chunks/`

## 已上传内容说明

首个提交中已经包含以下类型内容：

- Python RAG 主体代码
- `webapp/` 前后端工程代码
- `data/manifest/` 下的清单文件
- `eval/` 下的评估记录与报告
- 项目说明与过程文档

如果后续想让仓库更干净，可以进一步把以下目录加入忽略并从 Git 跟踪中移除：

- `data/manifest/`
- `eval/conversations/`
- `eval/reports/`

## 后续日常提交流程

以后继续开发时，直接使用下面这套命令即可：

```powershell
cd D:\PythonProject\PythonProject\RAG2\RAG2
git status
git add .
git commit -m "your commit message"
git push
```

如果只是查看当前远程仓库配置：

```powershell
git remote -v
```

如果需要查看当前分支与跟踪关系：

```powershell
git branch -vv
```

## 常见问题排查

### 1. 报错：`Recv failure: Connection was reset`

这类问题通常是网络连接被中断，不一定是 Git 仓库地址错误。可按以下顺序排查：

```powershell
git config --global http.version HTTP/1.1
git config --global --get http.proxy
git config --global --get https.proxy
```

如果发现配置了代理，但代理已失效，可清除：

```powershell
git config --global --unset http.proxy
git config --global --unset https.proxy
```

然后重新执行：

```powershell
git push -u origin main
```

### 2. 报错：`Invalid username or token`

这表示网络已通，但 GitHub 认证失败。常见解决方式：

- 使用 GitHub PAT
- 使用 Git Credential Manager
- 改用 SSH 推送

SSH 方式示例：

```powershell
git remote set-url origin git@github.com:lucaswindfloor/RAG.git
git push -u origin main
```

## 推荐的仓库整理动作

如果准备把该仓库长期作为公开项目维护，建议后续补做以下整理：

1. 收紧 `.gitignore`，排除运行产物与评估日志
2. 整理 `README.md`，补充启动方式、架构说明与截图
3. 检查 `data/` 下是否存在不适合公开的测试素材
4. 视需要拆分“代码仓库”和“实验数据仓库”

## 快速检查命令

用于确认当前仓库状态的常用命令：

```powershell
git status
git remote -v
git branch -vv
git log --oneline -n 5
```

## 结论

本项目已经成功上传到 GitHub，当前可直接按标准 Git 流程继续迭代开发与推送。
