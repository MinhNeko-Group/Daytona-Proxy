# Daytona-Proxy

HTTP forward proxy viết bằng Python chuẩn, hỗ trợ HTTP và HTTPS qua `CONNECT`. Dùng proxy này làm upstream cho Daytona để chuyển tiếp lưu lượng HTTP(S) của sandbox ra Internet.

## Tính năng

- Không cần dependency Python bên ngoài.
- Xác thực bằng token qua HTTP Basic proxy auth hoặc Bearer.
- Chặn loopback, private, link-local và các IP không public sau khi phân giải DNS theo mặc định.
- Hỗ trợ HTTP proxy request và tunnel HTTPS `CONNECT`.
- Có thể chạy trực tiếp bằng Python hoặc đóng gói với Docker.

> **Bảo mật:** Không triển khai proxy mở. Đặt `PROXY_AUTH_TOKEN` thành secret ngẫu nhiên mạnh và chỉ lưu trong phần quản lý secrets của Railway/Daytona. Proxy này không giải mã TLS bên trong tunnel HTTPS. `PROXY_ALLOW_PRIVATE=true` tắt hàng rào chặn mạng nội bộ và không được khuyến nghị. Kiểm tra điều khoản sử dụng của Railway trước khi cung cấp dịch vụ proxy.

## Triển khai trên Railway

Proxy cần cổng **TCP công khai** để nhận HTTP proxy và HTTPS `CONNECT`. Hãy dùng **Railway TCP Proxy**, không dùng HTTP domain thông thường.

1. Tạo project/service từ repository này trên Railway.
2. Trong **Variables**, đặt `PROXY_AUTH_TOKEN` bằng secret ngẫu nhiên mạnh. Có thể tạo secret bằng `python3 -c 'import secrets; print(secrets.token_urlsafe(32))'`. Không đặt token thật trong Git.
3. Đặt `PROXY_HOST=0.0.0.0`, `PROXY_PORT=8080`, `PROXY_ALLOW_PRIVATE=false`.
4. Deploy service. Trong **Settings → Networking → TCP Proxy**, tạo TCP Proxy trỏ tới internal port `8080`. Railway sẽ cấp hostname và public port, ví dụ `name.proxy.rlwy.net:15140`.
5. Dùng **hostname và port TCP được cấp** ở bước Daytona bên dưới. Không dùng HTTP domain của Railway thay cho TCP Proxy.

Railway cung cấp port TCP public riêng; port public đó có thể khác internal `PROXY_PORT`. Ứng dụng phải lắng nghe trên cổng nội bộ đã cấu hình trong TCP Proxy.

## Cấu hình Daytona — cách khuyến nghị

Daytona có trường **`outbound_proxy_url`** để nối egress của sandbox tới upstream proxy của bạn. Khi tạo sandbox với trường này, Daytona lưu URL an toàn và tự đặt `HTTP_PROXY`/`HTTPS_PROXY` bên trong sandbox cho các HTTP(S) client hỗ trợ proxy. Thông tin proxy được đặt lúc **tạo sandbox**; nếu sandbox hiện có được tạo mà chưa cấu hình, hãy tạo sandbox mới với URL này.

Ví dụ dùng Python SDK Daytona:

```python
import os
from daytona import Daytona
from daytona.v0 import CreateSandboxFromSnapshotParams

# Lưu URL đầy đủ trong secret manager / biến môi trường, không ghi token vào Git.
proxy_url = os.environ["DAYTONA_OUTBOUND_PROXY_URL"]

daytona = Daytona()
sandbox = daytona.v0.create(
    CreateSandboxFromSnapshotParams(outbound_proxy_url=proxy_url)
)
print(sandbox.id)
```

Giá trị của `DAYTONA_OUTBOUND_PROXY_URL` có dạng:

```text
http://<TOKEN>@<TCP_PROXY_HOST>:<TCP_PROXY_PORT>
```

Thay host/port bằng địa chỉ TCP Proxy Railway đã cấp. Server này nói HTTP proxy thường, kể cả khi nó dùng `CONNECT` để tunnel HTTPS, vì vậy URL bắt đầu bằng `http://`. `token_urlsafe()` chỉ sinh ký tự URL-safe; nếu token tự chọn có ký tự đặc biệt, URL-encode phần username.

Ví dụ: Railway cấp `daytona-proxy.proxy.rlwy.net:15140`, và secret là `abc...xyz`, thì URL có dạng `http://abc...xyz@daytona-proxy.proxy.rlwy.net:15140`.

### Chỉnh `daytona-net.sh` (tùy chọn)

Cách ưu tiên vẫn là `outbound_proxy_url` ở trên; không cần tự chỉnh `daytona-net.sh` trong trường hợp đó. Nếu môi trường của bạn **thực sự dùng** một script `daytona-net.sh` để khởi chạy tiến trình và bạn muốn đặt biến proxy trong shell, có thể thêm đoạn sau vào script:

```bash
# DAYTONA_PROXY_URL phải được truyền qua secret/env của môi trường chạy.
: "${DAYTONA_PROXY_URL:?Set DAYTONA_PROXY_URL in your secret manager}"
export HTTP_PROXY="$DAYTONA_PROXY_URL"
export HTTPS_PROXY="$DAYTONA_PROXY_URL"
export http_proxy="$DAYTONA_PROXY_URL"
export https_proxy="$DAYTONA_PROXY_URL"
export NO_PROXY="${NO_PROXY:-localhost,127.0.0.1,::1}"
export no_proxy="$NO_PROXY"
```

Để các biến được giữ trong shell gọi script, hãy **source** script thay vì chạy nó như tiến trình con:

```bash
source ./daytona-net.sh
# Sau đó chạy tiến trình cần truy cập Internet
python3 app.py
```

Nếu script khởi chạy ứng dụng trực tiếp, hãy đặt các `export` ở trước lệnh khởi chạy. Không commit URL chứa token vào `daytona-net.sh`. Việc export biến trực tiếp chỉ có tác dụng với tiến trình đọc các biến proxy và **không thay đổi firewall/network policy của Daytona**; với Daytona, hãy cấu hình `outbound_proxy_url` khi tạo sandbox. Một số chương trình không tôn trọng `HTTP_PROXY`/`HTTPS_PROXY` và sẽ không đi qua proxy.

Daytona cũng có `domain_allow_list`/network policy. Nếu đặt allow list, chính sách có thể giới hạn đích rất chặt và chặn các domain khác dù proxy đã cấu hình; chỉ bật khi cần và thêm đủ domain mà ứng dụng của bạn sử dụng. Tier/tổ chức Daytona có thể áp dụng hạn chế cấp tổ chức cao hơn.

## Kiểm tra proxy

Từ một máy có thể truy cập public TCP endpoint, thử HTTPS qua proxy:

```bash
curl --proxy "http://${PROXY_AUTH_TOKEN}@<TCP_PROXY_HOST>:<TCP_PROXY_PORT>" \
  --connect-timeout 10 -I https://example.com/
```

Kết quả hợp lệ thường có status từ website đích (ví dụ `200`, `301` hoặc `403`), không phải lỗi xác thực `407` hay lỗi gateway từ hosting. Không in/chia sẻ URL proxy có token trong log hoặc ticket công khai.

## Chạy bằng Docker

```bash
docker build -t daytona-proxy .
docker run --rm -p 8080:8080 \
  -e PROXY_AUTH_TOKEN="$(python3 -c 'import secrets; print(secrets.token_urlsafe(32))')" \
  -e PROXY_PORT=8080 \
  daytona-proxy
```

Ứng dụng bind vào `0.0.0.0`. Nếu nền tảng cấp một cổng khác, đặt `PROXY_PORT` bằng cổng nội bộ đó. Nếu không đặt `PROXY_PORT`, ứng dụng dùng `PORT` do nền tảng cung cấp, rồi quay về `8080`.

## Biến môi trường

| Biến | Mặc định | Mô tả |
|---|---:|---|
| `PROXY_AUTH_TOKEN` | bắt buộc | Secret tối thiểu 24 ký tự |
| `PROXY_HOST` | `0.0.0.0` | Địa chỉ bind |
| `PROXY_PORT` | `PORT`, nếu có; nếu không `8080` | Cổng nội bộ lắng nghe; đặt tường minh theo yêu cầu hosting |
| `PORT` | theo nền tảng hoặc không đặt | Cổng fallback thường dùng bởi hosting Python/web |
| `PROXY_TIMEOUT` | `30` | Thời gian chờ tối đa khi không có dữ liệu, tính bằng giây |
| `PROXY_ALLOW_PRIVATE` | `false` | Cho phép đích private/reserved (không khuyến nghị) |
| `LOG_LEVEL` | `INFO` | Mức log Python |

## Chạy trực tiếp và kiểm thử

```bash
export PROXY_AUTH_TOKEN="$(python3 -c 'import secrets; print(secrets.token_urlsafe(32))')"
python3 proxy.py
```

```bash
python3 -m unittest discover -s tests -v
```

## Tài liệu nền tảng

- [Daytona — Network Limits / Outbound proxy](https://www.daytona.io/docs/en/network-limits/)
- [Railway — TCP Proxy](https://docs.railway.com/networking/tcp-proxy) và [Variables](https://docs.railway.com/variables)

## Giấy phép

MIT. Xem [`LICENSE`](LICENSE).
