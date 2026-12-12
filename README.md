# Daytona-Proxy

HTTP forward proxy viết bằng Python chuẩn, hỗ trợ HTTP và HTTPS qua `CONNECT`. Proxy chạy trên Railway TCP Proxy; Daytona sử dụng proxy bằng cách cài các biến môi trường vào `/etc/profile.d/daytona-net.sh`.

## Tính năng và bảo mật

- Không cần dependency Python bên ngoài.
- Tạo username/password ngẫu nhiên mỗi lần process khởi động; ghi thông tin này vào Railway logs để người dùng cấu hình.
- Chỉ chấp nhận HTTP Basic proxy authentication; phải đúng cả username lẫn password.
- Luôn chặn loopback, private, link-local và IP không public sau khi phân giải DNS. Không có tùy chọn mở truy cập private.
- Hỗ trợ HTTP forward request và tunnel HTTPS `CONNECT`.

> **Giữ bí mật credentials:** Railway logs có username/password đang hoạt động. Bất kỳ ai xem được logs đều có thể dùng proxy. Không chia sẻ logs công khai. Credentials mới được tạo mỗi lần process khởi động; sau deploy/restart, lấy credentials mới trong logs và chạy lại file cấu hình Daytona. Chỉ chạy một replica vì mỗi replica có cặp credentials riêng.
>
> **Lưu ý mã hóa:** Railway TCP Proxy chuyển tiếp raw TCP; phiên bản này dùng HTTP Basic trên kết nối tới proxy và không tự bật TLS. Basic chỉ mã hóa dạng Base64, không mã hóa đường truyền. Không dùng credentials nhạy cảm qua mạng không tin cậy nếu chưa bọc kết nối bằng TLS ở tầng ngoài.

## Triển khai trên Railway

1. Tạo project/service từ repository này trên Railway.
2. Trong **Variables**, đặt `PROXY_PORT=8080`. `PROXY_HOST` mặc định là `0.0.0.0`; không cần đặt biến token hay biến allow-private.
3. Deploy ứng dụng. Mở **Deployments → View Logs** và lấy username/password từ dòng `Generated proxy credentials`. Lưu chúng an toàn.
4. Trong **Settings → Networking → TCP Proxy**, tạo TCP Proxy tới internal port `8080`.
5. Ghi lại public hostname và port Railway vừa cấp, ví dụ `name.proxy.rlwy.net:15140`. Dùng hostname và port này trong bước Daytona bên dưới. Không dùng HTTP domain của Railway thay cho TCP Proxy.

Public TCP port Railway có thể khác `PROXY_PORT` nội bộ. Ứng dụng phải bind đúng cổng nội bộ mà TCP Proxy trỏ tới. Railway TCP Proxy chuyển raw TCP, cần thiết cho HTTPS `CONNECT`.

## Cấu hình Daytona bằng file tải về

Tải file [`daytona-net-setup.sh`](https://raw.githubusercontent.com/MinhNeko-Group/Daytona-Proxy/main/daytona-net-setup.sh) về (hoặc tải bằng lệnh dưới đây), rồi **source** trong Bash hiện tại:

```bash
curl -fsSLo daytona-net-setup.sh \
  https://raw.githubusercontent.com/MinhNeko-Group/Daytona-Proxy/main/daytona-net-setup.sh
source ./daytona-net-setup.sh
```

File sẽ hỏi lần lượt:

1. Railway TCP Proxy hostname (chỉ hostname, không gồm `http://` hay port).
2. Railway public TCP port.
3. Username từ Railway logs.
4. Password từ Railway logs (khi nhập sẽ không hiện trên màn hình).

Sau đó file ghi proxy settings vào `/etc/profile.d/daytona-net.sh`, đặt quyền file chỉ cho user hiện tại đọc, tạo bản sao lưu nếu file đã tồn tại, rồi source file đó ngay trong shell hiện tại. Các shell login mới sẽ nạp cấu hình này tự động. Cần Bash, Python 3, và quyền root hoặc `sudo` để ghi vào `/etc/profile.d`.

**Quan trọng:** Phải dùng `source ./daytona-net-setup.sh` để các biến có hiệu lực ngay trong shell đang mở. Nếu chạy bằng `bash daytona-net-setup.sh`, thay đổi môi trường chỉ tồn tại trong tiến trình con; sau đó hãy chạy `source /etc/profile.d/daytona-net.sh` trong shell hiện tại.

File sẽ đặt `HTTP_PROXY`, `HTTPS_PROXY`, `http_proxy`, `https_proxy`, và `NO_PROXY`/`no_proxy`. Không lưu credentials trong Git hoặc gõ chúng trực tiếp vào command line.

> Script chỉ cấu hình biến proxy cho chương trình tôn trọng các biến này; nó không thay đổi firewall hoặc chính sách mạng của Daytona. Sandbox phải được phép kết nối tới Railway TCP host/port. Nếu chính sách egress của Daytona chặn kết nối đó, cấu hình shell không thể vượt qua firewall; khi đó hãy dùng `outbound_proxy_url` của Daytona lúc tạo sandbox để Daytona nối tiếp egress proxy tới Railway.

Sau khi cấu hình, kiểm tra mà không phải nhập lại credentials:

```bash
curl --proxy "$HTTPS_PROXY" --connect-timeout 10 -I https://example.com/
```

Kết quả hợp lệ thường trả về status website đích, ví dụ `200`, `301` hoặc `403`. Lỗi `407` thường nghĩa là credentials sai/cũ; lỗi timeout có thể là port sai hoặc kết nối bị chặn.

## Chạy trực tiếp hoặc Docker để kiểm thử

```bash
python3 proxy.py
```

Hoặc:

```bash
docker build -t daytona-proxy .
docker run --rm -p 8080:8080 -e PROXY_PORT=8080 daytona-proxy
```

Khi chạy, credentials ngẫu nhiên sẽ xuất hiện trong log. Không chạy proxy công khai nếu bạn không thể bảo vệ và kiểm soát quyền xem logs.

## Biến môi trường

| Biến | Mặc định | Mô tả |
|---|---:|---|
| `PROXY_HOST` | `0.0.0.0` | Địa chỉ bind |
| `PROXY_PORT` | `PORT`, nếu có; nếu không `8080` | Cổng nội bộ proxy lắng nghe |
| `PORT` | do Railway/runtime cung cấp hoặc không đặt | Cổng fallback nếu không đặt `PROXY_PORT` |
| `PROXY_TIMEOUT` | `30` | Thời gian chờ tối đa khi không có dữ liệu, tính bằng giây |
| `LOG_LEVEL` | `INFO` | Mức log; thông tin credentials vẫn được ghi ở mức `WARNING` |

Credentials được tạo ngẫu nhiên khi khởi động, không đặt qua biến môi trường. Các IP không public luôn bị chặn; không có cờ `allow private`.

## Kiểm thử

```bash
python3 -m unittest discover -s tests -v
```

## Tài liệu

- [Daytona — Network Limits / Outbound proxy](https://www.daytona.io/docs/en/network-limits/)
- [Railway — TCP Proxy](https://docs.railway.com/networking/tcp-proxy)
- [Railway — Variables](https://docs.railway.com/variables)

## Giấy phép

MIT. Xem [`LICENSE`](LICENSE).
