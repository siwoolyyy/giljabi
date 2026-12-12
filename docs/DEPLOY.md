# 시연 서버 띄우기 (Amazon Linux 2023 + CloudFront)

발표용으로 `https://xxxx.cloudfront.net` 주소에 길잡이를 띄우는 방법입니다. 도메인을 따로 사지 않아도 되고, HTTPS는 CloudFront 기본 인증서로 무료입니다.

```
https://xxxx.cloudfront.net  →  CloudFront  →  EC2 (길잡이, 8501 포트)
```

비밀번호를 공유한 참여자는 같은 시연 여정 목록을 보고, **서버에 로그인한 Claude·Codex 계정**의 사용량을 사용합니다. 시연에는 공개 가능한 입력만 사용하고 비밀번호는 참가자에게 별도로 전달하세요.

## 1. EC2 만들기

- AMI는 **Amazon Linux 2023**을 사용합니다. 앱은 `ec2-user` 계정으로 실행합니다.
- **Elastic IP**를 붙입니다. 붙이지 않으면 껐다 켤 때 주소가 바뀌어 CloudFront 설정을 다시 해야 합니다.
- 보안 그룹 인바운드:
  - SSH 22: 내 IP만
  - TCP 8501: 소스에 관리형 prefix list **`com.amazonaws.global.cloudfront.origin-facing`** (CloudFront에서 오는 접속만 허용)

## 2. 앱 설치

```bash
sudo dnf install -y git python3.11 python3.11-pip bubblewrap openssl
git clone https://github.com/siwoolyyy/giljabi.git /home/ec2-user/giljabi-live
cd /home/ec2-user/giljabi-live
python3.11 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
```

PyTorch 코드 과제를 채점할 서버에는 같은 가상환경에 CPU용 PyTorch도 설치합니다. 격리 채점은 이 가상환경을 읽기 전용으로 마운트하므로, 채점 중 패키지를 내려받을 필요가 없습니다.

```bash
.venv/bin/python -m pip install 'torch==2.14.1' --index-url https://download.pytorch.org/whl/cpu
.venv/bin/python -c 'import torch; print(torch.__version__)'
```

같은 `ec2-user` 계정으로 Claude Code와 Codex CLI를 설치하고 로그인합니다. 이미 설치한 CLI는 해당 설치 명령을 건너뛰세요.

```bash
curl -fsSL https://claude.ai/install.sh | bash
curl -fsSL https://chatgpt.com/codex/install.sh | sh
claude auth login
codex login --device-auth
```

## 3. 비밀번호 설정

```bash
sudo install -d -m 700 /etc/giljabi
sudo bash -c 'umask 077; set -C; openssl rand -hex 16 > /etc/giljabi/demo-password'
```

비밀번호 파일이 이미 있다면 생성 명령을 건너뛰세요. 시연 앱은 systemd 자격 증명 파일에서 비밀번호를 읽으며, 비밀번호가 설정되지 않으면 여정 화면을 열지 않습니다.

## 4. CloudFront 배포 만들기

| 항목 | 값 |
|---|---|
| Origin domain | EC2 **퍼블릭 IPv4 DNS** (`ec2-xx-xx-xx-xx.ap-northeast-2.compute.amazonaws.com`) |
| Protocol | HTTP only, 포트 **8501** |
| Viewer protocol policy | Redirect HTTP to HTTPS |
| Allowed HTTP methods | GET, HEAD, OPTIONS, PUT, POST, PATCH, DELETE |
| Cache policy | **CachingDisabled** |
| Origin request policy | **AllViewer** |
| WAF | 사용 안 함 (시연용) |

배포에 표시된 호스트 이름을 `STREAMLIT_BROWSER_SERVER_ADDRESS`에 입력합니다. `https://`와 경로를 빼고 호스트 이름만 넣으세요. 설치할 서비스는 기본 엔진을 `claude-code+codex`로 설정합니다. 채점 프로세스는 Bubblewrap을 사용해 작업 파일과 네트워크 접근을 제한합니다.

```bash
printf 'STREAMLIT_BROWSER_SERVER_ADDRESS=%s\n' 'xxxx.cloudfront.net' | sudo tee /etc/giljabi/streamlit.env
sudo install -m 644 deploy/giljabi.service /etc/systemd/system/giljabi.service
sudo systemctl daemon-reload
sudo systemctl enable --now giljabi
curl -fsS http://127.0.0.1:8501/_stcore/health
```

`https://xxxx.cloudfront.net`에서 비밀번호를 입력해 여정 화면을 확인합니다. Streamlit의 실시간 연결(WebSocket)에 필요한 요청 헤더를 위 표의 AllViewer 정책이 전달합니다.

## 5. 코드 업데이트 반영

```bash
cd /home/ec2-user/giljabi-live
git pull --ff-only origin main
.venv/bin/python -m pip install -r requirements.txt
sudo install -m 644 deploy/giljabi.service /etc/systemd/system/giljabi.service
sudo systemctl daemon-reload
sudo systemctl restart giljabi
```

서비스 로그는 `sudo journalctl -u giljabi -n 50`에서 확인합니다. 여정 데이터는 `data/`에 있으므로 업데이트 전에 별도로 백업할 수 있습니다.

앱 자체 테스트는 `.venv/bin/python -m pytest -q tests`로 실행하세요. `data/` 아래에 있는 사용자 과제는 미완성 풀이에서 실패하도록 구성되어 있습니다.

## 비용과 정리

- 비용은 EC2 유형, 가동 시간, EBS, 공인 IPv4, CloudFront 요금제와 AI 계정 사용량에 따라 달라집니다.
- 시연을 끝내면 `sudo systemctl disable --now giljabi`로 앱을 종료할 수 있습니다. EC2와 배포를 시연 전용으로 만들었다면 보존할 데이터를 백업한 뒤 해당 리소스를 정리하세요.
