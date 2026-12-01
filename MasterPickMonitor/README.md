# Master Pick Monitor

App desktop (PySide6) theo dõi picking trên WMS Shopee: mỗi zone còn bao nhiêu đơn Flow/Dynamics, bao nhiêu picker, COT sắp tới,
và panel Assign để gán picker. Mỗi máy mở 1 cửa sổ Chrome (Playwright), người dùng tự đăng nhập + chọn kho; app gọi API ngay
trong trang đã đăng nhập (không lưu mật khẩu/token, nhịp gọi chậm, gặp 403/429 thì dừng).

## Chạy thử
```
py -m venv .venv && .venv\Scripts\activate
pip install -r requirements.txt
py main.py --mock     # dữ liệu giả, xem giao diện, không cần WMS
py main.py            # chạy thật: bấm "Đăng nhập WMS", đăng nhập, chọn kho
```
Cần cài Google Chrome hoặc Microsoft Edge trên máy (app dùng trình duyệt có sẵn, không tải thêm trình duyệt).

## Việc cần làm ở lần chạy thật đầu tiên (Tab Setting)
1. Nhập **Email đăng nhập WMS** (API productivity cần) rồi **Lưu và áp dụng**.
2. Mỗi nhóm: kiểm tra **Flow Pick Group / Dynamic Wave Group** (nút *Sync group từ WMS…* để chọn theo tên). ID mặc định lấy từ spec
   Assign Picker Pro (VNN, tháng 10/2026) và có thể đã cũ; kho khác VNN bắt đầu với danh sách rỗng.
3. Kiểm tra **COT** từng nhóm và giờ ngừng báo; chỉnh **ngưỡng Flow/Picker, Dynamics/Picker** (mặc định 20 và 1 là giá trị tạm).
Cài đặt lưu theo từng kho tại `%LOCALAPPDATA%\MasterPickMonitor\settings_<kho>.json`; có nút Xuất/Nhập file để chép sang máy khác.

## Quy tắc hiển thị
- Ô zone: **xanh** khi Flow/Picker ≥ ngưỡng **và** Dynamics/Picker ≥ ngưỡng (ngưỡng 0 = tắt; nhóm không có Flow hoặc Dynamics thì bỏ qua phần đó);
  còn lại **đỏ** (ít việc/nhiều picker, cần điều người). Zone chưa có picker: nhãn "Chưa có picker", không đỏ, xếp cuối.
- Thứ tự: risk = (Flow/hệ số + Dynamics) / Picker, thấp lên trước (hệ số mặc định 20, chỉnh trong Setting).
- Flow đếm **đơn**, Dynamics đếm **task** (cộng theo `zone_list`). Picker gán N zone tính 1/N mỗi zone.
- COT: mỗi nhóm có nhiều mốc; nhãn hiện mốc gần nhất chưa qua **giờ ngừng báo** (mỗi mốc 1 giờ riêng). Số đơn trên nhãn = `created_count`
  trong bảng COT theo mốc HH:MM; top 5 zone = Flow (`pre_allocate_loc` của API COT) + Dynamics (task có `cut_off_time` đúng mốc).
- Picker "đang hoạt động" = có scan pick trong giờ tròn hiện tại (tuỳ chọn gộp giờ trước ở đầu giờ).

## Đóng gói .exe và phát hành cập nhật
```
build.bat            # tạo dist\MasterPickMonitor.exe (PyInstaller, kèm icon)
```
Phát hành bản mới: (1) tăng `VERSION` trong `mpm/__init__.py`, build lại; (2) tạo **Release** trên GitHub, upload exe
(không để exe trong repo vì giới hạn 100 MB/file); (3) **sau khi** Release đã publish mới sửa `version.json`
(`version`, `download_url`, `changelog`, `sha256` — lấy bằng `certutil -hashfile dist\MasterPickMonitor.exe SHA256`) rồi commit.
App kiểm tra `version.json` khi mở, so phiên bản theo số, hỏi Yes/No, tải về và thay file bằng bat. App chưa ký số nên Windows SmartScreen có thể cảnh báo.

## Test
`py -m unittest tests.test_core` (logic lõi). `tests/test_ui_smoke.py` chỉ chạy khi KHÔNG có PySide6 (dùng PySide6 giả để bắt lỗi luồng Python).

## Giới hạn đã biết
- Giao diện Qt, Playwright, auto-update và đóng gói .exe chưa được chạy thử trên Windows thật khi viết (xem ghi chú bàn giao).
- Panel Assign mới có luồng chính (Email→Ops ID, resolve staff, `mass_adjust`, verify). Chưa có tự sửa Flow Pick qua `create_picker_skill`
  và fallback picker ngoài WHS base; Type "Only Dynamic"/"Only Flow" chưa có request xác nhận thật — test 1 NV mỗi Type trước khi gán hàng loạt.
- Đường dẫn Sync (group/zone), tên cookie CSRF (`csrftoken`) và selector kho (`.whs-select .ssc-select-single-value`) lấy từ spec, chưa xác minh trên kho khác.
