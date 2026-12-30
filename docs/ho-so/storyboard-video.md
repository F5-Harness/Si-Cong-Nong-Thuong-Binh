# Storyboard video demo

**Trạng thái:** bản nháp, chờ Tech Lead và V2 duyệt (#22). Quay ngày 30/12 sau 15:00 (#36), cảnh 3-6 quay app với dữ liệu mẫu (mock, seed 7).

Tổng thời lượng: **2 phút 40 giây**, 8 cảnh (đề án của BTC, mục 6.1: 2-3 phút, giải thích vấn đề, giải pháp, phần đóng góp của đội và nội dung đã kiểm thử). Màn hình theo wireframe: [Giám sát](../ux/01-giam-sat.png), [Tín hiệu](../ux/02-phan-tich-tin-hieu.png), [Phát lại](../ux/03-phat-lai.png).

## Tóm tắt

| Cảnh | Thời gian | Thời lượng | Nội dung | Hình |
|---|---|---|---|---|
| 1 | 0:00-0:15 | 15 s | Vấn đề | Hình tự làm |
| 2 | 0:15-0:35 | 20 s | Ý tưởng | Sơ đồ hình học 2 UE, UAV, gNB |
| 3 | 0:35-0:55 | 20 s | Khử nền tĩnh (minh họa) | Màn Tín hiệu |
| 4 | 0:55-1:15 | 20 s | Phát hiện và theo dõi | Màn Giám sát, mức Theo dõi |
| 5 | 1:15-1:30 | 15 s | UAV tới gần vùng cấm | Màn Giám sát, mức Cảnh báo |
| 6 | 1:30-1:55 | 25 s | UAV vào vùng cấm | Màn Giám sát, mức Khẩn |
| 7 | 1:55-2:15 | 20 s | Đã kiểm thử gì | Khung chữ, số bài kiểm thử |
| 8 | 2:15-2:40 | 25 s | Đóng góp của đội, giới hạn và bước tiếp theo | Khung chữ, tên đội |

## Lời thoại nháp

### Cảnh 1. Vấn đề

- **Hình:** bản đồ tự vẽ khu vực quanh sân bay, một UAV nhỏ bay tới.
- **Chữ trên hình:** "6/2025 - 3/2026: 42 chuyến bay và hơn 5.000 khách của Vietnam Airlines bị ảnh hưởng trực tiếp vì UAV. Nguồn: Thanh Niên, 8/2026" (nguồn [1] của thuyết minh).
- **Lời:** "Một chiếc UAV nhỏ bay lạc vào khu vực sân bay có thể đe dọa máy bay đang cất, hạ cánh. Nhưng UAV nhỏ và bay thấp nên rất khó phát hiện sớm."

### Cảnh 2. Ý tưởng

- **Hình:** hai thiết bị phát cố định, UAV và trạm gốc 5G; đường tín hiệu phản xạ từ UAV hiện dần. Nếu #112 vào `dev` trước 15:00 thì quay góc 3D của app thay cho sơ đồ tự vẽ.
- **Lời:** "AirGuard thử một cách khác: tận dụng chính tín hiệu 5G. Tín hiệu từ hai thiết bị phát cố định phản xạ qua UAV rồi tới trạm gốc. Từ phần phản xạ đó, hệ thống ước lượng UAV ở đâu và bay hướng nào."

### Cảnh 3. Khử nền tĩnh (minh họa)

- **Hình:** màn Tín hiệu; để tắt SVD khoảng 5 giây, rồi bấm bật; khoanh vệt nền tĩnh ở Doppler 0 trước và sau, rồi khoanh mục tiêu.
- **Chữ trên hình:** "Dữ liệu mô phỏng: minh họa cách khử nền tĩnh bằng SVD".
- **Lời:** "Đây là hình minh họa trên dữ liệu mô phỏng. Phản xạ từ nhà cửa tạo một vệt đậm ở Doppler 0, mạnh hơn UAV rất nhiều. Khử nền tĩnh này bằng SVD thì vật đang bay mới hiện rõ."

Bản đồ "Sau SVD" của mock đã bỏ sẵn nền tĩnh, không phải kết quả của bộ lọc (#97 chưa merge). Không nói như app đã chạy SVD.

### Cảnh 4. Phát hiện và theo dõi

- **Hình:** màn Giám sát, tạm dừng ở khoảng 0:05; chọn UAV-01 để mở thẻ chi tiết.
- **Lời:** "Trên màn hình giám sát, người trực thấy ngay có mấy mục tiêu, đang ở đâu, bay hướng nào, cao bao nhiêu và nhanh bao nhiêu. UAV còn cách vùng cấm hơn 250 mét nên ở mức Theo dõi."

### Cảnh 5. Tới gần vùng cấm

- **Hình:** phát từ 0:06; mức chuyển sang Cảnh báo; dòng mới hiện trong Diễn biến. Có thể thay bằng UAV-04 ở 0:36.
- **Lời:** "Khi UAV tới cách vùng cấm 250 mét, hệ thống chuyển sang mức Cảnh báo, ghi lại thời điểm và cho biết UAV còn cách vùng bao xa."

### Cảnh 6. Vào vùng cấm

- **Hình:** phát từ 0:41; UAV-01 vào vùng, banner Khẩn; dừng ở khoảng 0:44, bấm Xác nhận. Nếu có #112: bật "Trình diễn" lúc lên Khẩn, sau đó tắt rồi mới bấm Xác nhận, vì chế độ này ẩn nút Xác nhận.
- **Lời:** "Khi UAV vào vùng cấm, cảnh báo lên mức Khẩn. Người trực xác nhận và báo người có thẩm quyền. AirGuard chỉ phát hiện và cảnh báo, quyết định luôn thuộc về con người."
- **Chữ trên hình, 6 giây cuối:** "Thiết kế đầy đủ có hai lớp: vào vùng cấm bay là Cảnh báo; vào hoặc được dự báo sắp vào hành lang cất hạ cánh là Khẩn. Phần này đang được tích hợp."

### Cảnh 7. Đã kiểm thử gì

- **Hình:** khung chữ: số bài kiểm thử tự động, kiểm tra trên mỗi pull request, hợp đồng dữ liệu, đặc tả toán của mô hình kênh (#66).
- **Lời:** "Đến nay nhóm có hơn `[số bài kiểm thử]` bài kiểm thử tự động cho phần tính toán và giao diện, và kiểm tra lại sau mỗi lần sửa mã nguồn. Nhóm chưa có số đo độ chính xác phát hiện. Đó là bước tiếp theo."

Chạy lại `make test` và `npm --prefix frontend run test` trên `dev` ngay trước khi quay rồi mới điền số. Mốc tham khảo: `a3cefa9` có 425 bài Python và 128 bài giao diện (theo review của Thạch ở #75). Không lấy số đo từ mock.

### Cảnh 8. Đóng góp của đội, giới hạn và bước tiếp theo

- **Hình:** một dòng cho mỗi phần việc của đội, ba dòng chữ ngắn về giới hạn và bước tiếp theo, sau đó là tên đội.
- **Lời:** "Nhóm năm sinh viên tự xây dựng bộ mô phỏng và giao diện, đang hoàn thiện phần xử lý tín hiệu, có AI hỗ trợ lập trình. Đây mới là kết quả mô phỏng. Bước tiếp theo là thử với tín hiệu 5G thật, khi có đủ giấy phép. AirGuard: thêm một lớp cảnh báo cho bầu trời sân bay."

## Màn hình và trạng thái app bắt buộc

Danh sách này là phạm vi UI tối thiểu cho video. Phần không có ở đây thì chưa cần làm vì video.

| # | Màn hình | Trạng thái cần có | Cảnh |
|---|---|---|---|
| 1 | Tín hiệu | SVD tắt: thấy rõ vệt nền tĩnh ở Doppler 0 | 3 |
| 2 | Tín hiệu | SVD bật: vệt nền giảm; mục tiêu có nhãn "Phát hiện 1, 2…" | 3 |
| 3 | Giám sát | 1 UAV mức Theo dõi, có quỹ đạo | 4 |
| 4 | Giám sát | Thẻ chi tiết: hướng bay, độ cao, tốc độ, khoảng cách | 4 |
| 5 | Giám sát | UAV cách vùng ≤ 250 m, mức Cảnh báo, có dòng mới trong Diễn biến | 5 |
| 6 | Giám sát | Mức Khẩn, UAV ở trong vùng, có banner | 6 |
| 7 | Giám sát | Bấm Xác nhận, trạng thái đổi | 6 |
| 8 | Tín hiệu, Giám sát | Nhãn "Dữ liệu mô phỏng"; màn Tín hiệu ghi "minh họa", chưa chạy SVD (#117); màn Giám sát có thêm "© OpenStreetMap" | 3-6 |

Màn Phát lại không có cảnh riêng; dùng để tua tới đúng thời điểm khi quay cảnh 4-6.

**Các mốc trong mock** (`alerts.json`, seed 7). Sát lúc đổi mức, dữ liệu nhấp nháy qua lại dưới 1 giây, nên dừng hình sau mốc "ổn định".

| UAV | Mốc |
|---|---|
| UAV-01 | Theo dõi từ đầu; Cảnh báo lúc 0:06,7, ổn định từ 0:07,4; vào vùng, Khẩn lúc 0:42,2, ổn định từ 0:42,9 |
| UAV-02 | Theo dõi suốt lần chạy |
| UAV-03 | Xuất hiện lúc 0:10, mất dấu từ 0:30 |
| UAV-04 | Xuất hiện lúc 0:33; Cảnh báo lúc 0:35,5, ổn định từ 0:36,5 |

Mock chỉ có một lớp vùng: Cảnh báo khi UAV còn ở ngoài và cách vùng không quá 250 m, Khẩn khi vào vùng. Mock không có hành lang và không có dự báo, nên lời cảnh 4-6 không được nói app đã làm hai việc này.

**Phương án dự phòng.** Màn Tín hiệu không quay được thì dùng hai ảnh Range-Doppler xuất từ Python (V2 đã đồng ý), giữ nguyên chữ "minh họa".

## Yêu cầu khi quay và dựng

- [ ] Quay app từ `dev` sau khi khóa giao diện; ghi lại commit và seed. Cảnh 3-6 luôn thấy chữ "Dữ liệu mô phỏng"
- [ ] Quay ở 1440×900 hoặc 1920×1080; ở 1280×720 góc 3D bị chú giải che thẻ chi tiết (review #112)
- [ ] Phụ đề tiếng Việt cho toàn bộ lời thoại
- [ ] Hình ngoài có ghi nguồn; ưu tiên hình tự làm
- [ ] Không quay lộ thông tin cá nhân, thông báo hay tab khác
- [ ] Thời lượng bản cuối từ 2 đến 3 phút

## Cần chốt

- [x] Điều kiện 3 mức cảnh báo của thiết kế, theo [persona-flow.md](../ux/persona-flow.md) (#43). Video quay bằng mock nên dùng quy tắc một lớp vùng ở trên
- [x] V2: đồng ý chuẩn bị ảnh Python dự phòng cho cảnh 3
- [x] Dữ liệu quay cảnh 3-6: mock seed 7 (Thạch, review #75), vì pipeline chưa nối xong
- [ ] Ai thu giọng, ai dựng video: chốt trước 15:00 ngày 30/12 (#36)
