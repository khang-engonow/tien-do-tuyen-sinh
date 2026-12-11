# Tiến độ mục tiêu tuyển sinh · Engonow

Trang theo dõi tiến độ KPI tuyển sinh cho các phòng ban của Engonow. Trang chỉ có tỷ lệ % so với mục tiêu, tỷ lệ chuyển đổi lead và bình quân thu mỗi học viên mới. Không có số tiền tổng, số học viên, số lead hay mục tiêu tuyệt đối.

- `index.html`, `app.js`: giao diện và biểu đồ (d3).
- `dash-lite.js`: phần chạy trang, đọc dữ liệu trong `data/`.
- `data/kpi.json`: từng kỳ KPI (06 đến hết 05 tháng sau) và ba chỉ số của mỗi kỳ.
- `data/daily.json`: doanh thu mới cộng dồn theo ngày của từng kỳ, tính bằng % mục tiêu.
- `data/leads.json`: chuyển đổi lead, nguồn lead, nhóm lý do không chốt và tiến độ chăm sóc theo tháng, chỉ có tỷ lệ % và số ngày (từ 08/12/2026).
- `tools/`: ba script mà tác vụ định kỳ chạy để tạo các file trong `data/` (`kpi_progress.py`, `publish_data.py`, `leads_progress.py`). Script tự chặn khi có số lớn, dấu hiệu lộ số tuyệt đối.
- `tools/kpi_progress.py` v3 (từ 11/12/2026): file HEO đổi tên tab ngày 09/12/2026. Đọc tab `KPI HEO <năm>` vùng A7:N21 (Tháng, Target HV, HV mới, doanh thu tuyển mới đã trừ kênh AC, target doanh thu, tỷ lệ thu học phí; không đọc cột O trở đi vì là thưởng, lương) và tab `NEW SALES yyyy-mm` (Timestamp, Collection). Tab `KPI HEO 2025` còn bố cục cũ nên đọc hai vùng B1:G16 và J1:L16 qua `--kpi-legacy`, bỏ qua cột thưởng và lương cứng. Tái tục = tỷ lệ thu học phí; kỳ đã chốt mà sheet để trống thì giữ % tái tục đã đăng trên trang (`--prev data/kpi.json`, CEO chốt 11/12/2026). Mức "cuối kỳ nếu giữ tốc độ" của Tái tục trong kỳ đang chạy tối đa 100%, vì tỷ lệ thu học phí không vượt 100%.
- `tools/leads_progress.py` v2 (từ 08/12/2026): mỗi lần chỉ đọc ba khối tháng cuối của sổ lead; các tháng cũ hơn lấy từ một file trạng thái đặt ngoài repo (kho riêng tư). File trạng thái có số dòng của sổ lead nên không bao giờ được đưa vào repo này; script tự chặn khi `--state-out` nằm trong một repo git. Cứ 30 ngày script yêu cầu đọc đủ một lần để bắt các thay đổi muộn ở tháng cũ.
- `tools/report_pdf.py` (từ 08/12/2026): dựng báo cáo một trang A4 (PDF và PNG) cùng tin nhắn Zalo ngắn từ `data/kpi.json` và `data/leads.json` để gửi kèm mỗi lần cập nhật. Không ghi vào repo; tự kiểm tra 1 trang, font, bảng màu, chữ chồng nhau và con số bị chặn. Font trong `tools/report_fonts/` là Be Vietnam Pro và Lora (giấy phép SIL Open Font License).

Dữ liệu được cập nhật định kỳ từ sheet KPI nội bộ của Khối Vận hành. Không sửa tay các file trong `data/`.

Hồ sơ theo dõi KPI (EO-QMS-SOP-KPI-01) · Khối Vận hành Engonow.
