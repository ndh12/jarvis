# WSL 설정 가이드 (서버 PC)

서버 PC(Windows)에서 쓰는 리눅스 환경인 **WSL Ubuntu의 기본 설정을 바꾸는 작업**입니다. 할 일은 3단계입니다.

---

## 1단계: Windows 쪽 설정 (`.wslconfig`)

**WSL에 메모리와 네트워크를 어떻게 줄지** 정하는 파일입니다.

| 항목 | 의미 |
|---|---|
| `memory=20GB` | WSL이 쓸 수 있는 RAM 최대치. 나머지는 Windows(엑셀·한글)가 씀 |
| `swap=4GB` | RAM이 모자랄 때 디스크를 4GB까지 대신 씀 |
| `networkingMode=mirrored` | WSL이 Windows와 같은 네트워크를 씀. WSL 서버에 `localhost`나 같은 사내망 다른 PC에서 바로 접속할 수 있음 |
| `dnsTunneling=true` | 인터넷 주소를 찾는 방식을 안정적으로 바꿈 (VPN 환경 등에서 도움) |

**제일 쉬운 방법:** PowerShell에서 아래 명령을 입력합니다.

```powershell
notepad $env:USERPROFILE\.wslconfig
```

"새 파일을 만들까요?"라고 물으면 **예**를 누르고, 아래 내용을 붙여넣은 뒤 저장합니다. 이렇게 하면 이름 끝에 `.txt`가 붙는 문제가 생기지 않습니다. 파일이 이미 있으면 기존 내용에 합칩니다.

```ini
[wsl2]
memory=20GB
swap=4GB
networkingMode=mirrored
dnsTunneling=true
```

> ⚠️ 서버 PC RAM이 **32GB 이상**이면 20GB, **16~24GB**면 `memory=12GB` 정도가 적당합니다. RAM 용량은 작업 관리자 → 성능 → 메모리에서 확인합니다.
>
> ⚠️ 엑셀·한글을 같이 쓰다가 메모리가 부족하면 `memory=16GB`로 낮춥니다.
>
> ⚠️ `mirrored`는 Windows 11(22H2 이상)에서만 됩니다. 버전은 `Win+R` → `winver`로 확인합니다. Windows 10이면 `networkingMode`와 `dnsTunneling` 두 줄은 뺍니다.

---

## 2단계: Ubuntu 쪽 설정 (`/etc/wsl.conf`)

`systemd=true`를 켜면 **서버 프로그램(Docker, DB, 백엔드 등)을 서비스로 등록해서 자동 실행**할 수 있습니다. 서버로 쓰려면 꼭 필요한 설정입니다.

Ubuntu 터미널에서:

```bash
sudo nano /etc/wsl.conf
```

기존 내용은 그대로 두고 아래 2줄을 추가합니다.

```ini
[boot]
systemd=true
```

- 저장: `Ctrl+O` → `Enter`
- 종료: `Ctrl+X`

---

## 3단계: 재시작해서 적용

PowerShell에서:

```powershell
wsl --shutdown
```

그다음 Ubuntu를 다시 열면 설정이 적용됩니다. (실행 중이던 다른 WSL 작업도 함께 종료됩니다.)

---

## 적용 확인 (Ubuntu에서)

```bash
free -h              # total이 20GB 근처면 메모리 설정 OK
ps -p 1 -o comm=     # "systemd"라고 나오면 systemd OK
```
