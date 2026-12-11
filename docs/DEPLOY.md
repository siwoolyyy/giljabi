# 시연 서버 띄우기 (EC2 + CloudFront 기본 도메인)

발표용으로 `https://xxxx.cloudfront.net` 주소에 길잡이를 띄우는 방법입니다. 도메인을 따로 사지 않아도 되고, HTTPS는 CloudFront 기본 인증서로 무료입니다.

```
https://xxxx.cloudfront.net  →  CloudFront  →  EC2 (길잡이, 8501 포트)
```

> ⚠️ 길잡이는 원래 개인 컴퓨터용입니다. 서버에 띄우면 비밀번호를 아는 사람은 모두 같은 여정 목록을 보고, 실제 엔진을 고르면 **서버에 로그인한 내 Claude·Codex 계정**을 씁니다. 코드 과제 채점은 제출 코드를 서버에서 실행합니다. 발표 기간에만 켜 두고 비밀번호는 청중에게만 알려 주세요.

## 1. EC2 만들기

- AMI: Ubuntu 24.04, 인스턴스: **t3.small** (메모리 2GB)
- **Elastic IP**를 붙입니다. 붙이지 않으면 껐다 켤 때 주소가 바뀌어 CloudFront 설정을 다시 해야 합니다.
- 보안 그룹 인바운드:
  - SSH 22: 내 IP만
  - TCP 8501: 소스에 관리형 prefix list **`com.amazonaws.global.cloudfront.origin-facing`** (CloudFront에서 오는 접속만 허용)

## 2. 앱 설치

```bash
sudo apt update && sudo apt install -y python3-venv git
git clone https://github.com/siwoolyyy/giljabi.git
cd giljabi
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
```

실제 엔진도 쓰려면 서버에 Claude Code와 Codex CLI를 설치하고 로그인합니다 (`ubuntu` 사용자로).

```bash
curl -fsSL https://claude.ai/install.sh | bash     # Claude Code
claude                                               # 안내에 따라 로그인 후 종료
sudo apt install -y nodejs npm && sudo npm install -g @openai/codex
codex login --device-auth                            # 브라우저에서 코드 입력
```

## 3. 비밀번호 설정과 상시 실행

```bash
echo 'GILJABI_PASSWORD=여기에-비밀번호' | sudo tee /etc/giljabi.env
sudo chmod 600 /etc/giljabi.env
sudo cp deploy/giljabi.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now giljabi
systemctl status giljabi          # active (running) 이면 성공
```

`GILJABI_PASSWORD`가 없으면 비밀번호 화면 없이 열립니다.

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

배포가 끝나면(수 분) `https://xxxx.cloudfront.net`으로 접속합니다. Streamlit의 실시간 연결(WebSocket)은 CloudFront가 그대로 지원합니다. 캐시를 켜면 화면이 깨지므로 CachingDisabled는 꼭 지켜 주세요.

## 5. 코드 업데이트 반영

```bash
cd ~/giljabi && git pull && sudo systemctl restart giljabi
```

## 비용과 정리

- 주로 EC2(t3.small)와 퍼블릭 IPv4 요금이 나옵니다. CloudFront는 시연 정도의 트래픽이면 무료 사용량 안에 들어갑니다.
- 발표가 끝나면 CloudFront 배포를 비활성화하고 삭제한 뒤, EC2를 종료하고 **Elastic IP를 해제**하세요. 해제하지 않은 Elastic IP는 계속 요금이 나옵니다.
