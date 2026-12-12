# Daytona-Proxy

HTTP forward proxy viết bằng Python chuẩn, hỗ trợ HTTP và HTTPS qua `CONNECT`, phù hợp để Daytona truy cập các dịch vụ mạng bên ngoài khi môi trường Daytona được cấu hình dùng proxy.

## Tính năng

- Không cần dependency Python bên ngoài.
- Xác thực proxy bằng bearer token hoặc Basic proxy auth.
- Chặn địa chỉ loopback, private, link-local và các IP không public sau khi phân giải DNS theo mặc định.
- Hỗ trợ HTTP proxy request và tunnel HTTPS `CONNECT`.
- Docker-ready, có timeout và đóng kết nối sau mỗi HTTP request.

> **Bảo mật:** Không triển khai proxy mở. Hãy đặt `PROXY_AUTH_TOKEN` thành giá trị ngẫu nhiên mạnh, chỉ mở cổng cần thiết, và truyền secret qua secret manager của nền tảng. Proxy này chuyển tiếp dữ liệu và không giải mã TLS bên trong tunnel HTTPS. `PROXY_ALLOW_PRIVATE=true` sẽ tắt hàng rào chống truy cập mạng nội bộ; chỉ dùng trong mạng tin cậy và khi thực sự cần.

## Chạy bằng Docker

```bash
docker build -t daytona-proxy .
docker run --rm -p 8080:8080 \
  -e PROXY_AUTH_TOKEN="$(python3 -c 'import secrets; print(secrets.token_urlsafe(32))')" \
  daytona-proxy
```

Ứng dụng lắng nghe trên `0.0.0.0:8080`. Khi triển khai trên máy chủ, dùng TLS ở lớp ingress nếu cần bảo vệ thông tin xác thực trên đường truyền và giới hạn truy cập ở firewall/network policy.

## Cấu hình Daytona

Đưa endpoint có thể truy cập từ workspace Daytona vào proxy variables (tùy cách Daytona khởi chạy workspace):

```text
HTTP_PROXY=http://<TOKEN>@<proxy-host>:8080
HTTPS_PROXY=http://<TOKEN>@<proxy-host>:8080
http_proxy=http://<TOKEN>@<proxy-host>:8080
https_proxy=http://<TOKEN>@<proxy-host>:8080
NO_PROXY=localhost,127.0.0.1,::1
```

Thay `<TOKEN>` bằng cùng giá trị `PROXY_AUTH_TOKEN`, và `<proxy-host>` bằng hostname/IP mà Daytona truy cập được. Nếu token có ký tự đặc biệt, URL-encode phần username hoặc dùng cấu hình proxy auth tương ứng của runtime. Không commit token thật vào repository. Proxy cần được host ở một mạng có đường ra Internet; tạo repo này không tự triển khai dịch vụ hay thay đổi cấu hình Daytona.

## Biến môi trường

| Biến | Mặc định | Mô tả |
|---|---:|---|
| `PROXY_AUTH_TOKEN` | bắt buộc | Secret tối thiểu 24 ký tự |
| `PROXY_HOST` | `0.0.0.0` | Địa chỉ bind |
| `PROXY_PORT` | `8080` | Cổng lắng nghe |
| `PROXY_TIMEOUT` | `30` | Timeout thao tác, tính bằng giây |
| `PROXY_ALLOW_PRIVATE` | `false` | Cho phép đích private/reserved (không khuyến nghị) |
| `LOG_LEVEL` | `INFO` | Mức log Python |

## Chạy trực tiếp

```bash
export PROXY_AUTH_TOKEN="$(python3 -c 'import secrets; print(secrets.token_urlsafe(32))')"
python3 proxy.py
```

## Kiểm thử

```bash
python3 -m unittest discover -s tests -v
```

## Giấy phép

MIT. Xem [`LICENSE`](LICENSE).
