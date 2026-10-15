# G8 Manual Control v2 (phase 0)

Chạy: `pip install starlette uvicorn` (đã có nếu máy cài FastAPI) → sửa `config.json` (base_url RCS) → bấm `start.bat` → mở `http://<IP-PC>:8000`.
Chỉ 1 cổng, không cần CORS / http.server riêng. Bản cũ `/proxy` vẫn còn để tương thích.

1. **Call robot (No Load)**: chọn robot, nhập Destination → template `G8ManualMove`.
2. **Assign task**: chọn robot (hoặc AUTO = hệ thống tự chọn), Start, Destination, Priority → template with_load của robot (FK02 = forkAutoTemplate2).
3. **Tasks & Priority**: bảng Issued/Not started (đổi priority bằng nút nhanh hoặc nhập score 500–100000) và bảng Running (chỉ xem). Server kiểm tra lại trạng thái trước khi đổi; task tạo tay (không có OrderId) không đổi được.

Lưu ý: chỉ `addTask` là đường dẫn đã biết chắc. `queryTaskList` / `updateTaskPriority` và tên trường là GIẢ ĐỊNH (sửa trong `config.json`); bấm **Test API** ở tab 3 để xem request/response thô và đối chiếu.
