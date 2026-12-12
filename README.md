# Daytona-Proxy

HTTP forward proxy viết bằng Python chuẩn, hỗ trợ HTTP và HTTPS qua `CONNECT`. Dùng proxy này làm upstream cho Daytona để chuyển tiếp lưu lượng HTTP(S) của sandbox ra Internet.

## Tính năng

- Không cần dependency Python bên ngoài.
- Xác thực bằng token qua HTTP Basic proxy auth hoặc Bearer.
- Chặn loopback, private, link-local và các IP không public sau khi phân giải DNS theo mặc định.
- Hỗ trợ HTTP proxy request và tunnel HTTPS `CONNECT`.
- Có thể chạy trực tiếp bằng Python hoặc đóng gói với Docker.

> **Bảo mật:** Không triển khai proxy mở. Đặt `PROXY_AUTH_TOKEN` thành secret ngẫu nhiên mạnh và chỉ lưu trong phần quản lý secrets của hosting/Daytona. Proxy này không giải mã TLS bên trong tunnel HTTPS. `PROXY_ALLOW_PRIVATE=true` tắt hàng rào chặn mạng nội bộ và không được khuyến nghị. Kiểm tra điều khoản sử dụng của hosting trước khi cung cấp dịch vụ proxy.

## Nền tảng hosting

Proxy cần một cổng **TCP công khai** có thể nhận cả yêu cầu HTTP proxy thông thường lẫn `CONNECT`. Chỉ việc chạy được Python hoặc có URL HTTPS chưa đảm bảo nền tảng chuyển tiếp được `CONNECT`.

| Nền tảng | Mức phù hợp | Lưu ý |
|---|---|---|
| **Railway** | **Khuyến nghị** | Tạo **TCP Proxy** tới cổng nội bộ của ứng dụng. Daytona cần dùng hostname và cổng TCP Railway cấp, không dùng HTTP domain thông thường. |
| **WispByte** | Có điều kiện | Dùng khi gói/server của bạn có cổng inbound TCP công khai và chính sách cho phép proxy. Bind đúng cổng được cấp trong Console. |
| **Render** | Không khuyến nghị cho public proxy này | Render Web Service nhận HTTP qua ingress; tài liệu không cam kết chuyển tiếp raw TCP/HTTP `CONNECT`. Private Service hỗ trợ giao thức/cổng TCP nhưng chỉ truy cập trong private network Render, không trực tiếp từ Daytona bên ngoài. |
| Hosting Python/container khác | Có điều kiện | Cần TCP inbound công khai, kết nối lâu đủ ổn định, và phải cho phép tunnel `CONNECT`; kiểm tra chính sách của nhà cung cấp. |

### Railway (khuyến nghị)

1. Tạo project/service từ repository này trên Railway.
2. Trong **Variables**, đặt `PROXY_AUTH_TOKEN` bằng secret ngẫu nhiên mạnh. Có thể tạo secret bằng `python3 -c 'import secrets; print(secrets.token_urlsafe(32))'`. Không đặt token thật trong Git.
3. Đặt `PROXY_HOST=0.0.0.0`, `PROXY_PORT=8080`, `PROXY_ALLOW_PRIVATE=false`.
4. Deploy service. Trong **Settings → Networking → TCP Proxy**, tạo TCP Proxy trỏ tới internal port `8080`. Railway sẽ cấp hostname và public port, ví dụ `name.proxy.rlwy.net:15140`.
5. Dùng **hostname và port TCP được cấp** ở bước Daytona bên dưới. Không dùng HTTP domain của Railway thay cho TCP Proxy.

Railway cung cấp port TCP public riêng; port public đó có thể khác internal `PROXY_PORT`. Ứng dụng phải lắng nghe trên cổng nội bộ đã cấu hình trong TCP Proxy.

### WispByte

1. Tạo Python server và đưa repository vào server (ví dụ qua GitHub integration hoặc file manager).
2. Trong Console, xem **Server info → Address**. Dùng port sau dấu `:` làm cổng lắng nghe, theo hướng dẫn WispByte.
3. Trong **Startup / Server Configuration**, đặt `PROXY_AUTH_TOKEN` và `PROXY_PORT` bằng cổng được cấp. Nếu biến `PROXY_PORT` không thể thêm ở panel, sửa startup command thành `PROXY_PORT=<cổng-được-cấp> python3 proxy.py`; vẫn nên giữ token trong biến cấu hình bí mật thay vì viết vào command.
4. Đặt startup command chạy `python3 proxy.py`, start server, rồi dùng đúng hostname và port được cấp để kiểm tra kết nối từ bên ngoài.

Chỉ tiếp tục nếu cổng đó thực sự nhận inbound TCP từ Daytona và gói/điều khoản WispByte cho phép chạy proxy. Nếu chỉ có web-domain/HTTP forwarding mà không có TCP port công khai, tunnel `CONNECT` có thể không hoạt động.

### Render

Có thể triển khai container/Python app thành Render Web Service và ứng dụng sẽ dùng `PORT` do Render cung cấp khi `PROXY_PORT` không được đặt. Tuy nhiên, Render Web Service là cổng HTTP(S) qua ingress, không phải cổng raw TCP; vì vậy không thể cam kết HTTPS `CONNECT` sẽ tới proxy như mong muốn. Render Private Service nhận các giao thức TCP nhưng chỉ có thể được truy cập qua private network của Render. Chỉ dùng Render cho proxy này nếu bạn đã xác minh đường public của dịch vụ chuyển tiếp `CONNECT` đúng cách; nếu không, chọn Railway TCP Proxy hoặc hosting có public TCP port.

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

Thay host/port bằng địa chỉ public TCP của provider. Server này nói HTTP proxy thường, kể cả khi nó dùng `CONNECT` để tunnel HTTPS, vì vậy URL thường bắt đầu bằng `http://`. `token_urlsafe()` chỉ sinh ký tự URL-safe; nếu token tự chọn có ký tự đặc biệt, URL-encode phần username.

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
- [Render — Web Services](https://render.com/docs/web-services) và [Private Services](https://render.com/docs/private-services)
- [WispByte — Startup Settings](https://wispbyte.com/kb/startup-settings) và [Host a Simple Website](https://wispbyte.com/kb/static-web-server)

## Giấy phép

MIT. Xem [`LICENSE`](LICENSE).
