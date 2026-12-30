# Design token của giao diện

Giá trị màu, font, bo góc nằm ở một chỗ: [frontend/src/index.css](../../frontend/src/index.css) (`@theme` của Tailwind). File này giải thích cách dùng, không chép lại mã màu. Trong component dùng tên token (`bg-surface`, `text-muted`), không viết mã màu.

## Màu

| Token | Dùng cho |
|---|---|
| `canvas` | Nền toàn màn hình |
| `surface` | Nền bảng, thẻ |
| `line` | Viền, đường kẻ |
| `ink` | Chữ chính |
| `muted` | Chữ phụ |
| `accent`, `on-accent` | Nút chính, viền focus, mục đang chọn; chữ trên nền `accent` |
| `<mức>` | Điểm, đường trên bản đồ |
| `<mức>-soft`, `<mức>-ink` | Nền và chữ của nhãn mức |
| `on-danger`, `on-warning`, `on-watch` | Chữ trên nền đặc của từng mức, ví dụ banner |

`<mức>` là `watch`, `warning`, `danger`.

## Mức cảnh báo

Mỗi mức khác nhau ở cả chữ, hình và màu. Hiển thị bằng component `AlertBadge`, không tự dựng lại.

| Mức | Nhãn | Hình |
|---|---|---|
| `watch` | Theo dõi | tròn, xanh dương |
| `warning` | Cảnh báo | thoi, vàng |
| `danger` | Khẩn | tam giác, đỏ |

Tương phản chữ phải từ 4.5:1. `frontend/src/tokens.test.ts` kiểm tra mọi cặp màu chữ/nền; thêm cặp mới thì thêm vào test.

## Nền sáng và nền tối

Giao diện có hai bộ màu, chuyển bằng nút trên thanh chọn màn hình. Mặc định nền sáng; lựa chọn lưu trong trình duyệt, `?theme=dark` hoặc `?theme=light` trên địa chỉ thắng lựa chọn đã lưu, và bị bỏ khỏi địa chỉ khi bấm nút. Hai kiểu bản đồ nền được tải sẵn lúc mở trang.

* Bộ tối nằm trong `@theme`; bộ sáng ghi đè bằng `:root[data-theme='light']`. Thêm token thì khai ở cả hai.
* Token `--color-scene-*` chỉ dùng cho mặt đất và khối nhà của cảnh 3D.
* Màu ban ngày của mô hình `.glb` nằm ở `frontend/src/map/dayPaint.ts`, cùng tên và thứ tự với `palette()` trong `frontend/scripts/build_airport.py`.
* Bộ sáng là bộ màu C (nền xám trung tính, màu đậm chỉ dành cho bất thường). Vàng Cảnh báo trên nền sáng chỉ đạt khoảng 2,7:1, nên dấu trên bản đồ sáng có viền `ink`; luôn kèm chữ và hình ▲ ◆ ●, vì đỏ và vàng khó phân biệt hơn với người mù màu lục.

## Màu vùng trên bản đồ

Tô theo mức mà vùng gây ra: vùng cấm bay (`kind: no_fly`) dùng màu `warning` (vàng); hành lang cất hạ cánh (`corridor`) và vùng một lớp không có `kind` (như mock, vào vùng là Khẩn) dùng màu `danger` (đỏ). Bản đồ có chú giải vì hai màu này trùng màu mức cảnh báo.

Chú giải là một thẻ ở cột phải, trên thanh phát lại: vùng, ký hiệu ● ◆ ▲, ○ cho mục tiêu mất dấu (hình rỗng màu `muted`) và ý nghĩa của vòng tầm. Ở góc phẳng, vùng một lớp có thêm chữ "Vùng cấm (tạm)" và mục tiêu mức Cảnh báo có nhãn mã.

## Chữ

* Be Vietnam Pro cho toàn giao diện; JetBrains Mono cho số đo (`font-mono`). Font đóng gói cùng app, không tải từ mạng.
* Cỡ chữ theo thang Tailwind:

| Class | px | Dùng cho |
|---|---|---|
| `text-xs` | 12 | Bảng, nhãn mức |
| `text-sm` | 14 | Nội dung |
| `text-base` | 16 | Tiêu đề thẻ |
| `text-2xl` | 24 | Tên app |
| `text-3xl` | 30 | Banner cảnh báo |
| `text-5xl` | 48 | Số đo chính |

## Khoảng cách và hình khối

* Khoảng cách theo thang 4 px của Tailwind: trong thẻ `p-5`, giữa các phần tử `gap-2` đến `gap-4`, lề màn hình `p-8`.
* Thẻ, tab và nút: `rounded-card` (4 px), viền `border-line`; thẻ thêm `shadow-card`. Nhãn mức: `rounded-full`.
* Banner Khẩn và Cảnh báo kiểu biển báo sân bay: khối góc vuông, nền đặc `<mức>`, chữ `on-<mức>`. Mỗi hàng trong danh sách mục tiêu là một dải, vạch `<mức>` ở mép trái.
* Không dùng quầng phát sáng hay kính mờ. Thẻ trượt vào bằng `animate-rise`.
* Mọi chuyển động phải tắt được khi hệ điều hành bật giảm chuyển động (`motion-reduce:`).

## Chạy

Cần Node 22.22.2+, 24.15+ hoặc 26+.

```bash
npm --prefix frontend ci
npm --prefix frontend run dev     # http://localhost:5173
npm --prefix frontend run test
npm --prefix frontend run lint
npm --prefix frontend run build
```

App đọc mock run trong `frontend/public/data/mock/` (không commit). Sinh bằng lệnh dưới đây:

```bash
uv run python -m airguard.io.mock --out frontend/public/data/mock
```

Dữ liệu theo [hợp đồng dữ liệu](../data-contract.md) `schema_version` 3; bản khác bị từ chối. Thêm vào địa chỉ: `?run=data/<thư mục>` để đọc lần chạy khác; `?fixture=1` hoặc `?fixture=30` để dùng dữ liệu giả nhiều mục tiêu. Bản đồ nền lấy từ [OpenFreeMap](https://openfreemap.org); mất mạng thì app hiện nền trống và báo rõ.
