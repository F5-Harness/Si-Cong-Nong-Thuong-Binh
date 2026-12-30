// Hằng số hiển thị chỉnh được. Không thuộc hợp đồng dữ liệu, không đổi mức của Python.
export const CLUSTER_RADIUS_PX = 36 // dấu Theo dõi cách nhau dưới mức này thì gom
export const RING_RADII_M = [250, 500, 750, 1000] // vòng tầm quanh gNB
export const LEVEL_DOWN_HOLD_S = 1 // Diễn biến chỉ ghi hạ mức khi đã giữ đủ lâu
export const MAP_TILT_DEG = 71 // góc nghiêng khi bật 3D, đủ thấp để đường băng chạy vào chiều sâu
export const MAP_MAX_PITCH_DEG = 75 // giới hạn khi kéo chuột (mặc định của MapLibre là 60)
export const RD_SCALE_DB = [0, 30] as const // thang màu chung của bản đồ trước và sau SVD
// Camera cảnh sân bay 3D: toàn cảnh trước, rồi bay vào vùng có UAV
export const AIRPORT_VIEW = { center: [106.657, 10.8156] as [number, number], zoom: 15.1, bearing: 35 }
export const FOCUS_VIEW = { zoom: 15.5, bearing: 62, hold_ms: 2600 }
// khung khi ẩn bảng để trình diễn: đủ trạm, UAV, ba nhà ga và đài kiểm soát
export const PRESENT_VIEW = { center: [106.6565, 10.8186] as [number, number], zoom: 15.35, bearing: 62 }
export const ORBIT_DEG_PER_S = 5
export const AIRPORT_WARM_UP_MS = 4000 // vẽ vô hình ngần này sau khi tải xong sân bay
// tháp trạm 5G phóng to nhiều nhất ngần này lần khi ở xa, về đúng tỉ lệ từ mức zoom này trở lên
export const GNB_SCALE = { max: 4, true_size_zoom: 17.5 }
