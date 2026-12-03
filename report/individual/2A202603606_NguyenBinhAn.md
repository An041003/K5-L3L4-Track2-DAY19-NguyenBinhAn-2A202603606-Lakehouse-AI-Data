# Báo cáo cá nhân — Lab 19

## 1. Thông tin

- Họ và tên: Nguyễn Bình An.
- MSSV: 2A202603606.
- Lớp/buổi thực hành: K5 · L3/L4 · Track2 · Day19.
- Ngày thực hiện: 03/12/2026.
- Repo bài nộp: [K5-L3L4-Track2-DAY19-NguyenBinhAn-2A202603606-Lakehouse-AI-Data](https://github.com/An041003/K5-L3L4-Track2-DAY19-NguyenBinhAn-2A202603606-Lakehouse-AI-Data).
- Commit code và bằng chứng: [`17068af8d3dc70a636739b08c964e57b5692520c`](https://github.com/An041003/K5-L3L4-Track2-DAY19-NguyenBinhAn-2A202603606-Lakehouse-AI-Data/commit/17068af8d3dc70a636739b08c964e57b5692520c), đã push lên nhánh `main`.
- Môi trường: Windows 11, Python 3.12.10, pytest 8.4.2, NumPy 2.0.2; dependency được cài trong `.venv` theo cấu hình đề bài.
- Commit nền của đề: `928a42e5b4e957af73319e24a3b80dc112491c88`. Phiên bản code dùng cho các log trong báo cáo có SHA-256 `cd70030a7af0552b151a0a9bff0b5a166a72ea3e270d6a26dede82d92f1e7d0c`.

## 2. Tóm tắt cách làm

Bài thực hành sử dụng corpus tổng hợp LogiX-VN và engine cục bộ được cấp. File bài làm được tích hợp vào [lab/src/template.py](../../lab/src/template.py), giữ nguyên chữ ký của chín hàm có sẵn và không sửa engine, raw-data hay bộ kiểm thử.

M1 ghim snapshot cùng cấu hình model, dimension, prompt và index vào run manifest, sau đó đọc lại manifest trên đĩa để truy xuất dữ liệu lịch sử. M2 đối chiếu quyền đọc trực tiếp metadata với thao tác ghi qua catalog. M3 quan sát riêng ba giai đoạn logical delete, expire snapshot và dọn file orphan. M4 tái sử dụng vector theo khóa nội dung kết hợp model và dimension. M5 chia dữ liệu theo depot để quan sát partition pruning. Phần S1 nâng format từ v2 lên v3, tạo sidecar xóa và đọc lại cả hai snapshot.

Engine lưu metadata/manifest bằng JSON và dữ liệu bằng JSONL, không tạo bảng Iceberg chuẩn. Embedder sinh vector xác định từ hash, không tải Qwen và không đo chất lượng embedding ngữ nghĩa. Vì vậy, kết quả dùng để chứng minh hành vi quản lý phiên bản và số lần gọi embedder trong mô phỏng.

## 3. Kết quả và bằng chứng

Các lệnh dưới đây chạy từ root repo bằng `.venv\Scripts\python.exe`. Log được ghi trực tiếp từ output chương trình bằng `verify.py` của bộ hỗ trợ Lab 19.

| Nhóm kiểm tra | Lệnh sau executable Python | Kết quả thực tế | Bằng chứng |
|---|---|---|---|
| FROZEN | `lab/tools/check_frozen.py` | 17/17 file khóa khớp; kiểm tra trước và sau đều thành công | Phép kiểm integrity cũng nằm trong log edge/FROZEN |
| Smoke | `lab/src/template.py` | Kết thúc thành công, exit code 0 | Các milestone chạy qua engine cục bộ |
| Core M1–M5 | `lab/tools/test_lab.py lab/tests/autograder -q -m "not stretch"` | 8 passed, 2 deselected, 0.90 giây | [pytest-core.txt](../../lab/results/pytest-core.txt) |
| Edge/FROZEN | `lab/tools/test_lab.py lab/tests/test_edge_cases.py lab/tests/test_frozen.py -q` | 20 passed, 3.35 giây | [pytest-edge.txt](../../lab/results/pytest-edge.txt) |
| Stretch S1 | `lab/tools/test_lab.py lab/tests/autograder -q -m stretch` | 2 passed, 8 deselected, 0.33 giây | [pytest-stretch.txt](../../lab/results/pytest-stretch.txt) |

Các thời gian trên là thời gian pytest báo trong lượt chạy đã lưu, không phải benchmark hiệu năng lakehouse. Các test bị deselect thuộc nhóm marker còn lại, không phải test thất bại.

### M1 — Time Travel và Run Manifest

`build_run_manifest` tạo đủ bảy trường định danh lượt chạy, bảng, snapshot và cấu hình xử lý. [run_manifest.json](../../lab/results/run_manifest.json) được M1 tạo thật, ghim bảng `logix.policy_chunks`, snapshot `1001`, model ID `Qwen3-Embedding-0.6B-LocalZeroKey`, dimension `64`, prompt `ops-assistant-v2.3` và index `cosine-mrl64-v1`.

Sau khi nạp corpus v1 và ghi manifest, chương trình cập nhật corpus v2 qua `replace_rows_by_key`. Manifest được đọc lại từ đĩa để lấy snapshot lịch sử. Hai test M1 trong log core xác nhận `CHUNK-COD-01A` chứa mức `1.5%` ở bản cũ và `2.0%` ở latest; bản lịch sử có tám chunk hash. Snapshot hiện tại vẫn là snapshot v2 và `read_did_not_rollback=True`.

Kết quả cho thấy chỉ ghim model và prompt chưa đủ để truy lại đầu vào: dữ liệu nguồn cũng cần được định danh theo snapshot. Time travel chỉ đọc phiên bản cũ; rollback là thao tác thay đổi con trỏ hiện tại qua một commit riêng. Khả năng đọc lịch sử còn phụ thuộc việc giữ snapshot và các file được tham chiếu.

### M2 — Direct Path và Catalog

`DirectPathTableReader` đọc được tám dòng từ metadata của bảng v1. Lệnh `write_rows` thực sự được gọi và phát sinh `PermissionError`; chương trình chỉ đặt `direct_write_blocked=True` sau khi bắt đúng ngoại lệ này. Sau đó, bảng được nạp qua catalog và append thêm một chunk minh họa tổng hợp có ID riêng, làm số dòng tăng lên chín và snapshot tiến lên. Test M2 trong log core kiểm tra cả bốn kết quả.

Trong engine này, đọc trực tiếp không cung cấp đường ghi hợp lệ. Catalog quản lý con trỏ metadata và dùng compare-and-swap để từ chối writer dựa trên phiên bản cũ. Các test edge kiểm tra xung đột writer và việc bảo toàn kết quả commit thắng. Cơ chế khóa và thay file cục bộ chưa chứng minh đặc tính của một distributed catalog.

### M3 — Delete-But-Still-There

Chunk `CHUNK-RECALL-01` được append trong commit riêng để có thể kiểm tra trực tiếp vòng đời file chứa chunk. Chương trình lấy trạng thái bằng cách đọc rows, gọi `Path.exists()` và thử truy cập snapshot cũ.

| Thời điểm | Chunk có trong latest | Snapshot trước delete đọc được qua catalog | File recall tồn tại |
|---|---|---|---|
| Sau logical delete | Không | Có | Có |
| Sau `expire_snapshots(keep_last=1)` | Không | Không; đọc phát sinh `KeyError` | Có |
| Sau `remove_orphan_files()` | Không | Không | Không |

Hai test M3 trong log core xác nhận các trạng thái trên và danh sách file orphan đã xóa không rỗng. Logical delete chỉ thay đổi cách đọc snapshot mới; expire loại snapshot cũ khỏi metadata hiện hành. File chỉ bị dọn khi không còn snapshot sống nào tham chiếu và bước orphan cleanup được thực hiện.

### M4 — Hash-Keyed Incremental Re-Embed

`reembed_incremental` sao chép danh sách vector hiện có và lập tập khóa `(chunk_hash, model_id, dimension)`. Mỗi chunk chỉ gọi embedder khi khóa chưa tồn tại; khóa mới được thêm ngay vào tập để tránh nhúng lặp trong cùng lượt. Các hàng vector cũ được giữ lại.

| Lượt xử lý | Số lần gọi embedder | Giải thích |
|---|---|---|
| Corpus v1, 64d | 8 | Chưa có vector cho tám nội dung |
| Corpus v2, 64d | 2 | Chỉ hai nội dung thay đổi tạo khóa mới |
| Corpus v2, 128d | 8 | Dimension đổi làm khóa khác cho cả tám nội dung |

Hai test M4 trong log core xác nhận tổng cộng 18 hàng vector, đồng thời có dimension 64 và 128. Giữ vector cũ giúp hỗ trợ cutover và truy lại cấu hình trước đó. Khi retrieval, vẫn phải chọn đúng nội dung, model và dimension; việc vector cũ còn tồn tại không có nghĩa mọi vector đều phù hợp với phiên bản dữ liệu mới.

### M5 — Partition Pruning

Chương trình tạo bảng với `depot_buckets=4`, `region_truncate=2`, nhóm corpus theo `depot_id` và append từng nhóm thành file riêng. Lệnh `explain_pruning(region_prefix='HN', depot_id='HN-CG')` đọc partition summary để chọn file, sau đó lọc rows.

Test M5 trong log core xác nhận có bốn file, ít nhất hai file bị bỏ qua, số file scan nhỏ hơn tổng số file và kết quả đúng hai chunk `CHUNK-COD-01A`, `CHUNK-COD-01B`. Pruning giảm phạm vi file cần đọc; row filter vẫn cần thiết vì nhiều giá trị có thể cùng bucket. Bucket dùng MD5 trong engine mô phỏng, nên không coi đây là phép kiểm tương thích bucket Iceberg production hoặc benchmark tốc độ truy vấn.

### Stretch S1: v2→v3 (tùy chọn, +5)

Bảng được tạo ở format v2 và nạp corpus, sau đó gọi `upgrade_to_v3()` và logical delete `CHUNK-SLA-04B`. Hai test trong [log stretch](../../lab/results/pytest-stretch.txt) xác nhận format hiện tại bằng 3; snapshot v2 đọc được tám dòng, snapshot sau delete đọc được bảy dòng. Các dòng còn lại có `_row_id` và tồn tại sidecar `puffin/dv-*.json`.

Việc nâng format và xóa ở snapshot mới vẫn cho phép đọc bản lịch sử. `_row_id` cung cấp định danh dòng để cơ chế deletion vector mô phỏng xác định dòng cần ẩn. Sidecar là JSON, không phải file Puffin binary chuẩn. Phần này được đối chiếu riêng với tiêu chí bonus tối đa +5.

## 4. Quyết định kỹ thuật

Quyết định chính là dùng khóa `(chunk_hash, model_id, dimension)` thay cho chỉ `chunk_id` để tái sử dụng embedding. Một chunk có thể giữ ID nhưng đổi nội dung; ngược lại, cùng nội dung khi đổi model hoặc dimension cần một vector thuộc cấu hình mới. Khóa kết hợp phản ánh đủ ba yếu tố này và giải thích được số lần gọi 8 → 2 → 8.

Các vector được lưu thêm thành hàng mới thay vì ghi đè. Đánh đổi là tăng dung lượng từ việc giữ lịch sử, đổi lại có thể tồn tại song song cấu hình cũ và mới trong giai đoạn cutover. Trong hệ thống thực tế, chính sách giữ và xóa vector cần gắn với lineage, phiên bản index và yêu cầu retention.

Với M3, tách chunk recall thành file riêng giúp quan sát chính xác điều kiện orphan cleanup. Nếu chunk cần xóa nằm chung file với dữ liệu vẫn được snapshot sống tham chiếu, không thể mặc định xóa toàn bộ file đó.

## 5. Khó khăn và cách xử lý

Python toàn cục có pytest 9.1.1 và NumPy 2.5.3, khác phiên bản đề yêu cầu. Một môi trường `.venv` riêng được tạo để cài pytest 8.4.2 và NumPy 2.0.2. Lượt cài đầu bị giới hạn kết nối mạng với lỗi `WinError 10013`; sau khi được cấp quyền tải dependency, quá trình cài đặt thành công. Không cần đổi requirements hoặc sửa code để xử lý vấn đề môi trường này.

Trong lượt xác minh đã lưu, smoke và tất cả nhóm test được chọn đều thành công. Không phát sinh lỗi chức năng cần sửa sau khi tích hợp template.

## 6. Tự đánh giá và sử dụng AI

Theo [rubric](../../docs/RUBRIC.md), M1, M3 và M4 là các điều kiện bắt buộc. Các test tương ứng đều đạt; M2, M5 và hai test S1 cũng đạt. Bằng chứng hiện có đáp ứng các hành vi được kiểm tra tự động của năm milestone core và phần stretch. Điểm chính tối đa là 100, bonus S1 tối đa là 5; kết quả test không thay thế việc TA đánh giá code, báo cáo và phần giải thích.

Codex được sử dụng để đối chiếu cấu trúc repo, kiểm tra chữ ký hàm và hash, cài môi trường, thực thi script xác minh, đọc log. 

Kết quả được kiểm chứng bằng chương trình và bộ test chính thức trên máy cục bộ. Log là output của các lượt chạy thật, manifest được sao chép từ file do M1 tạo sau khi hai test M1 thành công. Engine, dữ liệu, test và manifest FROZEN không bị thay đổi. Các giới hạn mô phỏng được trình bày riêng để tránh suy rộng kết quả thành đánh giá hệ thống production.

## 7. Tài liệu tham khảo

1. Tài liệu được cấp trong repo: [student_guide.md](../../docs/student_guide.md), [CHECKPOINTS.md](../../docs/CHECKPOINTS.md), [RUBRIC.md](../../docs/RUBRIC.md) và [SUBMISSION.md](../../docs/SUBMISSION.md), dùng để đối chiếu quy trình, hành vi và bằng chứng cần nộp.
2. [lakehouse_engine.py](../../lab/src/lakehouse_engine.py) và [phạm vi mô phỏng](../../docs/references/README.md), dùng để giải thích catalog, snapshot, xóa, partition pruning và embedder.
3. [Autograder](../../lab/tests/autograder/test_lab.py), [edge cases](../../lab/tests/test_edge_cases.py) và [FROZEN tests](../../lab/tests/test_frozen.py), dùng để đối chiếu các kết luận với điều kiện kiểm tra.
4. Bộ hỗ trợ cá nhân `Lab19_Lakehouse_Toolkit/day19_toolkit`: tham khảo `GUIDE.md`, `CHECKLIST.md` và chạy `verify.py` để thu log. Bộ hỗ trợ không được đưa vào bài nộp; các lệnh kiểm tra và bằng chứng thực tế được liệt kê tại mục 3.
5. File `template.py` cung cấp riêng được dùng làm nguồn tích hợp; phiên bản được định danh bằng SHA-256 ở mục 1. Công cụ AI hỗ trợ: Codex, phạm vi sử dụng trình bày tại mục 6.
