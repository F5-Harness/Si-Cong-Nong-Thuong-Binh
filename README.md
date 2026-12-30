# AirGuard 5G PoC

PoC phát hiện và theo dõi mục tiêu bay bằng tín hiệu 5G, cảnh báo khi mục tiêu đi vào vùng cấm quanh sân bay Tân Sơn Nhất.

Pipeline: `channel` (sinh kênh H[k, m]) → `dsp` (SVD, Range-Doppler, CFAR) → `tracker` (Gauss-Newton, EKF, Hungarian) → `geofence` (vùng cấm, mức cảnh báo) → giao diện (`frontend/`, React; `app/` là bản Streamlit dự phòng).

## Hiện trạng

- **Giao diện React** (`frontend/`) có hai màn chạy được, mặc định nền sáng; nút trên thanh điều hướng đổi sang nền tối:
  - **Giám sát:** bản đồ có vùng cấm hình chữ nhật giả lập, mục tiêu, mức cảnh báo; phát lại bản ghi bằng thanh thời gian. Nút "Góc nhìn 3D" nghiêng bản đồ và dựng sân bay Tân Sơn Nhất từ OpenStreetMap; cảnh này chỉ để minh họa, chiều cao nhà phần lớn là ước lượng. Ở góc 3D, nút "Trình diễn" ẩn danh sách mục tiêu, thẻ Diễn biến và khung đề xuất, rồi cho camera tự xoay quanh sân bay.
  - **Tín hiệu:** bản đồ Range-Doppler trước và sau khử nhiễu ở 3 CPI mẫu, kèm phát hiện.
- **Dữ liệu trên giao diện là dữ liệu mô phỏng tổng hợp (mock)** do `airguard.io.mock` sinh theo [hợp đồng dữ liệu](docs/data-contract.md), kể cả bản đồ Range-Doppler. Bản đồ "Sau SVD" là mock đã bỏ sẵn nền tĩnh, không phải kết quả SVD. Mock không chạy qua `channel` hay `dsp`, nên số trên giao diện không phải kết quả đo của thuật toán.
- **Mô-đun đã có code thật:**
  - bộ sinh kênh (`channel`);
  - bản đồ Range-Doppler (`dsp.range_doppler`);
  - ranh giới sân bay và tim hai đường băng Tân Sơn Nhất lấy từ OpenStreetMap (`data/geo/`). Giao diện chưa đọc tệp này; cảnh 3D dùng bản trích riêng `frontend/src/map/tsn-airport.json`, cũng từ OpenStreetMap;
  - hàm đổi tọa độ (`geofence.coordinates`).
- **Chưa có:**
  - khử nhiễu SVD và phát hiện CFAR (`dsp`, PR #97);
  - bám mục tiêu (`tracker`, PR #98);
  - cảnh báo theo vùng cấm (`geofence.assess`, PR #99);
  - chỉ số Pd, Pfa, RMSE và chạy Monte Carlo (`eval`).

  Vì vậy repo chưa có số liệu đo nào. `pipeline.py` vẫn dùng hàm giả trong `stubs.py`, và `python -m airguard` hiện chỉ in cấu hình đã gộp của kịch bản.
- **Giao diện Streamlit** (`app/`) mới là bản khung dự phòng.

## Chạy bản demo

Cần [uv](https://docs.astral.sh/uv/getting-started/installation/) (tự tải Python 3.11) và Node.js (phiên bản ở [frontend/README.md](frontend/README.md#cần-có)). Chạy trong Git Bash, hoặc terminal Linux/macOS, ở thư mục gốc repo. Lệnh dưới đây lấy đúng bản nộp, gắn tag `v1.0`; bỏ `--branch v1.0` để lấy bản phát hành mới nhất trên `main`.

```bash
git clone --branch v1.0 https://github.com/F5-Harness/Si-Cong-Nong-Thuong-Binh.git
cd Si-Cong-Nong-Thuong-Binh
uv sync --all-groups
npm --prefix frontend ci
uv run python -m airguard.io.mock --out frontend/public/data/mock   # sinh dữ liệu mô phỏng
npm --prefix frontend run dev                                       # mở địa chỉ Vite in ra, mặc định http://localhost:5173
```

Không có uv: chạy hai lệnh `npm`, rồi mở `http://localhost:5173/?fixture=30`. Dữ liệu khi đó được sinh ngay trong trình duyệt; màn Tín hiệu cần bản đồ Range-Doppler của mock nên không xem được. Tham số khác: [frontend/README.md](frontend/README.md).

## Bắt đầu nhanh

Cho người làm trên mã nguồn. Cần cài [uv](https://docs.astral.sh/uv/getting-started/installation/) và `make`. uv tự tải Python 3.11 nên không cần cài Python riêng. Lệnh của giao diện React: [frontend/README.md](frontend/README.md).

```bash
git clone https://github.com/F5-Harness/Si-Cong-Nong-Thuong-Binh.git
cd Si-Cong-Nong-Thuong-Binh
git switch dev    # làm việc trên dev; main chỉ nhận bản phát hành
make setup        # cài Python 3.11, thư viện theo uv.lock và git hook pre-commit
make test         # chạy pytest
make run          # in cấu hình đã gộp của S1, seed 7 (pipeline chưa nối, xem Hiện trạng)
make app          # mở bản Streamlit dự phòng tại http://localhost:8501
```

| Lệnh | Việc nó làm | Lệnh tương đương nếu không có `make` |
|---|---|---|
| `make setup` | Cài môi trường và hook pre-commit | `uv sync --all-groups` rồi `uv run pre-commit install` |
| `make test` | Chạy kiểm thử | `uv run pytest` |
| `make web-test` | Kiểm tra `frontend/` như CI: lint, test, build (cần `npm --prefix frontend ci` trước) | `npm --prefix frontend run lint`, `npm --prefix frontend test`, `npm --prefix frontend run build` |
| `make web` | Chạy giao diện React ([frontend/README.md](frontend/README.md)) | `npm --prefix frontend run dev` |
| `make cov` | Kiểm thử kèm báo cáo độ phủ | `uv run pytest --cov --cov-report=term-missing` |
| `make lint` | Chạy toàn bộ kiểm tra như CI (ruff, tệp lớn, YAML...) | `uv run pre-commit run --all-files` |
| `make check` | Trước khi mở PR sửa pipeline hay config: lint, test, chạy S1–S4 (hiện chỉ in cấu hình) | Ba lệnh trên, rồi `uv run python -m airguard --scenario S1 --seed 7` cho từng S1..S4 |
| `make fmt` | Tự sửa lỗi lint và định dạng code | `uv run ruff check --fix .` rồi `uv run ruff format .` |
| `make run SCENARIO=S2 SEED=1` | Chạy một kịch bản (hiện chỉ in cấu hình) | `uv run python -m airguard --scenario S2 --seed 1` |
| `make mock` | Sinh mock run cho giao diện vào `results/mock/` ([docs/data-contract.md](docs/data-contract.md)) | `uv run python -m airguard.io.mock` |
| `make app` | Chạy bản Streamlit dự phòng (bản khung) | `uv run --group app streamlit run app/streamlit_app.py` |

**Windows:** cài `make` bằng `winget install ezwinports.make` (mở lại terminal sau khi cài), hoặc dùng cột lệnh tương đương ở trên. Nên chạy lệnh trong Git Bash.

## Cấu trúc repo

```
src/airguard/
├── channel/    bộ sinh kênh H[k, m]             @pd-phuc
├── dsp/        SVD, Range-Doppler, CFAR         @PasserineVKK
├── tracker/    Gauss-Newton, EKF, Hungarian     @PasserineVKK
├── geofence/   vùng cấm, mức cảnh báo           @PasserineVKK
├── io/         schema, đọc ghi dữ liệu, config  @ThachTheStone
└── eval/       chỉ số, runner Monte Carlo       @ThachTheStone
frontend/       giao diện React                  @NgoHoangThaiDuong, @ntla2k6-cloud
app/            giao diện Streamlit (dự phòng)   @ThachTheStone
config/         base.yaml + scenarios/S1..S4.yaml
data/geo/       GeoJSON sân bay Tân Sơn Nhất     @PasserineVKK
tests/          pytest, đặt tên test_<mô-đun>_<chủ đề>.py
results/        kết quả chạy, không commit (đã có trong .gitignore)
```

Ai làm gì, ai duyệt và merge: [CONTRIBUTING.md](CONTRIBUTING.md#ai-làm-gì). Ai được GitHub tự nhờ review: [.github/CODEOWNERS](.github/CODEOWNERS).

## Cấu hình

`config/base.yaml` chứa tham số chung. Mỗi kịch bản trong `config/scenarios/` chỉ ghi lại những khóa khác với base. Trong code, đọc cấu hình bằng:

```python
from airguard.io.config import load_scenario

cfg = load_scenario("S1")  # base.yaml đã được gộp với scenarios/S1.yaml
```

## Hợp đồng dữ liệu

Kiểu dữ liệu nằm trong [src/airguard/types.py](src/airguard/types.py), nối các bước bằng `airguard.pipeline.run(cfg)`. Đơn vị SI, tọa độ ENU (m) gốc dưới gNB.

- `simulate(cfg, rng, t_start)` → kênh `H` phức, shape `(U, N, K, M)`: UE, anten gNB, tone SRS, lần SRS trong một CPI.
- `detect(H, cfg, cpi)` → `list[Detection(cpi, ue_id, r_bi, rdot_bi, theta, power_db)]`: `r_bi` = R1 + R2 (m), `rdot_bi` (m/s), `theta` góc tới (rad), `power_db` (dB so với nền nhiễu của bản đồ Range-Doppler); đo trên cả CPI, tham chiếu giữa CPI.
- `track(detections, cfg)` → `list[Track(track_id, cpi, x, y, z, vx, vy, vz)]`: vị trí (m) và vận tốc (m/s) ENU.
- `assess(tracks, cfg)` → `list[Alert(cpi, t, track_id, level, zone_id, distance_m)]`: mỗi trạng thái track một `Alert`; `t` (s) là cuối CPI, `level` ∈ `theo_doi`, `canh_bao`, `khan`, `distance_m` (m) tới vùng `zone_id` quyết định mức, bằng 0 khi hình chiếu ngang nằm trong vùng. Mức do geofence quyết định, không suy ra từ `distance_m` (chi tiết: [docs/data-contract.md](docs/data-contract.md)).
- Bước nào chưa có hàm thật thì lấy hàm giả trong [src/airguard/stubs.py](src/airguard/stubs.py). Có hàm thật cùng chữ ký thì đổi dòng import trong `pipeline.py`.

## Quy trình làm việc

Đọc [CONTRIBUTING.md](CONTRIBUTING.md); checklist mỗi phiên ở [AGENTS.md](AGENTS.md), cách kiểm thử ở [docs/TESTING.md](docs/TESTING.md). Tóm tắt:

1. Mỗi việc có một issue. Lấy `dev` mới nhất (`git switch dev && git pull --ff-only origin dev`), tạo nhánh `feat/<số-issue>-<tên-ngắn>` và merge trong vòng 1 ngày.
2. Mở PR vào `dev`, tiêu đề dạng `feat(dsp): ...`. Cần 1 người khác duyệt và CI xanh mới merge được; PR vào `dev` dùng squash merge.
3. Cuối mỗi sprint, DevOps phát hành `dev` → `main` và gắn tag `v0.N`. `main` là bản để demo và nộp.
4. Không push thẳng lên `dev` hay `main`. Không commit dữ liệu nặng hay khóa API.

Tài liệu khác: [docs/README.md](docs/README.md).

## Giấy phép

[MIT](LICENSE)
