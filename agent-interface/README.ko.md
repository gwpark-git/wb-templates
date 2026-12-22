# wb agent–interactive interface

대화형 과학 Application이 사용할 수 있는 작은 공통 작업 인터페이스입니다.
`wb_interactive`는 엄격한 JSON 계약, 비동기 로컬 작업, 상태, 결과 조회, 취소,
검증된 산출물 조회와 명시적으로 승인된 메모리 내 plot recipe 선택을 제공합니다.
이 패키지에는 Jupyter, 특정 Agent 제공자, 유료 모델, 과학 라이브러리, 네트워크 서비스가
필요하지 않습니다.

허용한 연산과 입력을 검사한 뒤 고정된 작업자가 처리합니다. 반환된 코드는 텍스트로 확인합니다. [영문 도식](README.md#what-runs-when-i-submit-a-task) · [Mermaid 원본](diagrams/agent-interface.mmd)

[English](README.md) / [설계, 계약, 보안 경계 — 영어](docs/ARCHITECTURE.org) /
[라이선스](LICENSE) / [출처와 범위](NOTICE.md)

## 선택형 시뮬레이션 예제

[자유확산 어댑터](examples/wb_diffusion_demo/solver.py)는 난수 시드를 지정해 경계가 없는 3차원 공간에서 독립 브라운 운동을 계산합니다. 신뢰하는 운영 코드가 어댑터를 직접 등록합니다. wheel에는 `wb_interactive`만 포함됩니다. [사용법과 검사](examples/wb_diffusion_demo/README.md)는 예제 소스에 있습니다. 클라이언트가 보낸 값으로 실행할 모듈을 선택할 수 없습니다.

## 설치와 실행

로컬 adapter는 POSIX의 `fcntl`, `O_NOFOLLOW`를 사용하며 Python 3.11+가 필요합니다.
복사한 하위 폴더에서 선택한 Python 환경에 설치합니다.

```sh
python3 -m pip install .
python3 -B -m unittest discover -s tests -v
```

```python
import time
from wb_interactive import LocalClient

client = LocalClient("my-new-task-store", allowed_operations=("integrate_decay", "plot_recipe"))
task_id = client.submit({
    "operation": "integrate_decay",
    "parameters": {"rate": 1.25, "upper": 4.0, "steps": 10000},
    "policy": {"execution": "sandbox", "data_access": "synthetic"},
})
while client.status(task_id)["state"] not in {"succeeded", "failed", "cancelled"}:
    time.sleep(0.02)
result = client.result(task_id)
if result["state"] == "succeeded":
    numerical_json = client.artifact(task_id, "numerical_result")
    review_only_python = client.artifact(task_id, "proposed_code").decode()
```

수치 예제는 합성 함수 `exp(-rate*x)`를 사다리꼴 공식으로 적분하고 독립적인 해석값과
비교합니다. 반환된 Python은 검토할 텍스트이며 worker는 고정된 허용 구현만 실행합니다.
노트북 호출이 열린 채로 기다릴 필요는 없습니다. 같은 저장소에 새 `LocalClient`를
연결하여 완료 결과를 조회할 수 있습니다. `cancel(task_id)`는 취소 요청이며 terminal
상태까지 조회해야 합니다. 이미 완료된 작업을 뒤늦은 취소로 되돌리지는 않습니다.

`allowed_operations`의 기본값은 빈 목록입니다. 운영자가 기능을 활성화해야 하며
요청이 스스로 권한을 늘릴 수 없습니다. 입력 크기, 수치 작업량은 제한되고 기본 동시
worker 수는 2개입니다. `start_workers=False`는 대기 상태를 만들고 `start(task_id)`로
시작합니다. 대기 작업은 실행 없이 취소됩니다. 동시 제출의 용량 경쟁 때문에 반환된
작업이 대기 상태라면 명시적으로 시작을 재시도해야 합니다. 자동 스케줄러는 없습니다.

## 데이터 대신 메타데이터로 plot 요청

```python
task_id = client.submit({
    "operation": "plot_recipe",
    "inputs": {"dataset_id": "local-curve", "columns": ["time", "response"]},
    "parameters": {"x": "time", "y": "response", "color_mode": "monochrome"},
    "policy": {"execution": "generate-only", "data_access": "metadata-only"},
})
```

완료 후 `result(task_id)["result"]["recipe"]`는 실행되지 않은 구조화 자료입니다.
신뢰하는 Application이 `validate_plot_recipe(recipe, approved_metadata)`로 검증한 뒤
자신의 명시적인 승인 판단에 따라 `apply_plot_recipe(recipe, local_datasets,
approved=True)`를 호출할 수 있습니다. 승인 인자가 없으면 거부합니다. 이 함수는
메모리에서 열을 선택할 뿐이며 표현식을 평가하거나 값들을 기록, 저장하지 않습니다.
Application이 plotting template으로 결과를 표시합니다. 생성 코드는 `exec`, `eval`이나
shell에 전달하지 않습니다.

첫 판본의 열 이름과 dataset ID는 짧은 일반 식별자만 허용합니다. 실제 행 데이터,
파일 경로, URL, 알 수 없는 필드, 임의 명령, 호스트 실행 정책 요청을 거부합니다.
열 이름 자체도 민감할 수 있으므로 어떤 메타데이터를 보낼지는 사용자가 정해야 합니다.

## 구현 상태와 한계

두 허용 연산의 로컬 adapter와 실제 subprocess, 수치 기준값, 취소, 오류, 산출물 검사가
구현되어 있습니다. 0.2.0은 운영자가 명시적으로 등록, 검토한 과학 adapter도 지원합니다.
[등록 계약 — 영어](docs/ADAPTERS.org)의 `capabilities()`는 각 adapter의 매개변수, 고유 결과
구조, 불투명한 읽기 전용 자원을 설명합니다. 작업 요청은 코드나 import, 명령, 파일 경로를
등록, 선택할 수 없습니다. 같은 JSON 의미를 사용하는 인증된 원격 전송 adapter는 **계획**이며,
HTTP listener, 공개 port, 인증정보 저장소, 원격 배포는 없습니다. Jupyter는 이 패키지를
사용하는 별도 Application입니다.

이 adapter는 OS sandbox가 아닙니다. 정책의 `sandbox` 문자열은 배치 의도를 나타내며
컨테이너를 만들거나 filesystem, network 권한을 없애지 않습니다. 실제 배포에서는 제한된
계정, 컨테이너와 mount, egress 정책이 필요합니다. 같은 UID로 동작하는 Agent는 그 계정의
mount, 작업 저장소, process에 계속 접근할 수 있습니다. worker에는 호출자의 환경변수와
인증정보를 전달하지 않고 고정 명령만 사용하지만, 이것으로 OS 차원의 격리가 보장되지는
않습니다.

작업 기록은 소유자의 보존 정책에 따라 남습니다. 비공개 작업 저장소를 공개 소스 폴더에
두거나 비공개 출력이 담긴 실행 노트북을 commit하지 마십시오. 갑작스러운 process, container
종료 시 active 상태가 남을 수 있습니다. 원래 client는 소유 worker의 종료를 관찰하지만
새 client는 중단된 옛 worker의 생존을 인증할 수 없습니다. 운영자 확인이 필요하며 자동
재시작, 재시도는 보장하지 않습니다.

영어 안내를 기준으로 작성한 한국어 문서입니다. 프로젝트 방향: Gunwoo Park.
로컬 준비는 공개 배포가 아닙니다.
