# PagePilot

Quản lý và đăng bài lên nhiều Fanpage bán hàng của chính bạn, qua Graph API chính thức. Giao diện TUI bằng `rich`, chạy tốt trên Termux.

## Cài trên Termux
```bash
pkg update && pkg upgrade -y
pkg install python git -y
cd pagepilot
pip install -r requirements.txt
python cli.py
```
Lần đầu app chạy ở chế độ **DRY-RUN** (mô phỏng, không gửi gì). Vào `9 → 1` để tắt khi muốn đăng thật.

## Lấy token (một lần)
1. Vào developers.facebook.com, tạo App (loại Business), thêm tài khoản của bạn làm admin/developer.
2. Mở Graph API Explorer, chọn App, xin User token với quyền `pages_show_list`, `pages_read_engagement`, `pages_manage_posts`.
3. Đổi sang long-lived User token (Access Token Debugger → Extend).
4. Trong PagePilot chọn `3` và dán User token: app lấy toàn bộ Page bạn quản lý kèm Page token. Page token sinh từ long-lived User token không hết hạn theo thời gian.

App ở chế độ Development vẫn đăng được lên Page mà bạn có vai trò. Không cần App Review cho Page của chính bạn.

## Nhập từ file
`.txt`, mỗi dòng: `page_id|page_token|tag`  (dòng bắt đầu bằng `#` bị bỏ qua), hoặc `.json` dạng list object.

## Đăng bài
Menu `6`: chọn Page theo số (`1,3`), khoảng (`1-4`), `all` hoặc tag. Hỗ trợ chữ, link, ảnh (URL hoặc file trên máy), hẹn giờ 10 phút đến 30 ngày. `@noidung.txt` để đọc nội dung từ file.

## An toàn
- Token lưu ở `data/pages.json` (quyền 600). Đừng chia sẻ file này; xuất danh sách mặc định không kèm token.
- Có nghỉ ngẫu nhiên giữa các Page, giới hạn bài/Page/ngày và tự backoff khi gặp rate limit.
- Đăng cùng một nội dung y hệt lên nhiều Page dễ bị giảm phân phối hoặc bị đánh spam. Hãy biến tấu theo từng Page.
- Phiên bản Graph API mặc định `v21.0`. Nếu Meta ngừng hỗ trợ, đổi trong Cài đặt.

## Cấu trúc
```
cli.py             TUI Termux (rich)
main.py            app Android (Kivy)
config/settings.py cấu hình (data/config.json)
core/page_store.py kho Page (JSON)
core/graph_client.py gọi Graph API, retry, dry-run
core/publisher.py  đăng hàng loạt
ui/dashboard.py    bảng, banner, menu (rich)
utils/logger.py    log theo ngày (logs/)
```

## Build APK Android (qua GitHub Actions, không cần cài gì trên máy)
1. Tạo repo GitHub (private càng tốt), upload toàn bộ thư mục này lên nhánh `main`. Nhớ giữ cả thư mục `.github`.
2. Vào tab **Actions → Build APK**, chờ build xong (lần đầu 20-40 phút).
3. Mở lần chạy đã xong, kéo xuống **Artifacts**, tải `pagepilot-apk`, giải nén lấy file `.apk`.
4. Cài vào điện thoại (cho phép cài từ nguồn không rõ). App lưu dữ liệu trong thư mục riêng của nó.

Lưu ý: bản APK dùng `main.py` (Kivy); bản Termux dùng `cli.py`. Ảnh nên dùng URL, vì quyền đọc bộ nhớ chưa được bật trong APK.
Nếu build lỗi, mở log của bước *Build with Buildozer* và gửi mình dòng lỗi.
