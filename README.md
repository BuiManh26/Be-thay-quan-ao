# Dịch vụ kết nối Colab

Backend Python/FastAPI nhận hai ảnh, chuyển đến API Colab và trả ảnh PNG.
Chỉ cần dịch vụ này và API Colab đang chạy; không phụ thuộc backend bán hàng.

Luồng xử lý: client → dịch vụ Python → API Colab → ảnh PNG → client.

## Cài đặt

Cần Python 3.11 trở lên. Chạy PowerShell trong thư mục dự án:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item -LiteralPath .env.example -Destination .env
```

Điền cấu hình kết nối trong `.env`:

```dotenv
COLAB_TRY_ON_URL=https://TEN-MIEN-CUA-BAN.ngrok-free.dev/api/try-on
COLAB_API_TOKEN=KHOA_API_CUA_COLAB
COLAB_TIMEOUT_SECONDS=180
```

URL phải là endpoint API đầy đủ, gồm `/api/try-on`. Khóa phải khớp với
`TRY_ON_API_TOKEN` của Colab. Cập nhật URL nếu ngrok đổi địa chỉ.

## Khởi động

```powershell
.\run.ps1
```

Mở `http://127.0.0.1:8081/docs` để thử API. Nếu PowerShell chặn script:

```powershell
.\.venv\Scripts\python.exe -m uvicorn app:app --host 127.0.0.1 --port 8081 --workers 1
```

Để thiết bị cùng mạng LAN kết nối, chạy `.\run.ps1 -Lan`, rồi gọi
`http://IP-LAN-LAPTOP:8081/`. Android Emulator dùng `http://10.0.2.2:8081/`.
Giữ một worker để chỉ xử lý một lượt tạo ảnh cùng lúc.
Sau khi sửa `.env`, dừng bằng Ctrl+C rồi chạy lại.

## API

| Endpoint | Chức năng |
| --- | --- |
| `GET /health` | Kiểm tra dịch vụ và trạng thái cấu hình. |
| `GET /ready` | Gọi `/health` của Colab, xác nhận `model_ready=true`. |
| `POST /api/try-on` | Gửi hai file `person` và `garment` bằng multipart/form-data; nhận `image/png`. |

Trong Swagger, gọi `/ready`, sau đó mở `/api/try-on` → **Try it out** → chọn
hai ảnh → **Execute**. API nhận file JPG/PNG, không nhận JSON Base64 hay productId.

Mỗi ảnh đầu vào tối đa 10 MiB, 20 triệu pixel, cạnh tối đa 8192 pixel;
tổng dữ liệu tải lên tối đa 22 MiB. PNG trong suốt được giữ nguyên khi chuyển tiếp.
Ảnh kết quả tối đa 16 MiB. Dịch vụ không chủ động lưu ảnh và không dùng cơ sở dữ liệu.

Mặc định không yêu cầu đăng nhập. Nếu đặt `INTERNAL_SERVICE_TOKEN` trong `.env`,
client phải gửi header `X-Service-Key` tương ứng khi gọi `/ready` và `/api/try-on`.
Trong Swagger, nhập khóa qua nút **Authorize**. Khóa này độc lập với `COLAB_API_TOKEN`.

Colab cần nhận `person` và `garment`, kiểm tra header `X-API-Key`, trả ảnh PNG;
endpoint `/health` của Colab cần trả JSON có `model_ready: true` khi sẵn sàng.

| HTTP | Ý nghĩa |
| --- | --- |
| 400/422 | Thiếu ảnh hoặc ảnh không hợp lệ. |
| 401 | Thiếu hoặc sai khóa dịch vụ nội bộ khi đã cấu hình. |
| 413 | Ảnh hoặc tổng dữ liệu quá lớn. |
| 502 | Sai URL/khóa Colab hoặc Colab trả kết quả không hợp lệ. |
| 503 | Thiếu cấu hình, Colab chưa sẵn sàng, mất kết nối hoặc đang có lượt xử lý khác. |
| 504 | Colab xử lý quá thời gian chờ. |

Dịch vụ không tự gửi lại yêu cầu tạo ảnh khi hết thời gian chờ.

## Kiểm tra

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m pytest -q
```

Các bài kiểm tra dùng API Colab mô phỏng và không cần GPU.
