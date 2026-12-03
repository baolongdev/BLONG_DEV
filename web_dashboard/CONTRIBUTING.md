# Đóng góp & quy trình phát triển

## 1. Thiết lập một lần

```bash
make setup          # bật git hooks + cài deps FE/BE
# hoặc chỉ bật hooks:
make setup-hooks
```

Lệnh trên đặt `core.hooksPath=.githooks`, kích hoạt hook **chặn commit/push trực tiếp vào `main`/`develop`**.

## 2. Mô hình nhánh (Git Flow)

| Nhánh         | Vai trò                                  | Vào bằng              |
| ------------- | ---------------------------------------- | --------------------- |
| `main`        | Bản phát hành ổn định (**được bảo vệ**)  | PR từ `develop`/hotfix |
| `develop`     | Tích hợp các tính năng                    | PR từ `feature/*`     |
| `feature/*`   | Tính năng mới                             | cắt từ `develop`      |
| `fix/*`       | Sửa lỗi thường                            | cắt từ `develop`      |
| `hotfix/*`    | Sửa khẩn cấp trên bản phát hành           | cắt từ `main`         |
| `release/*`   | Chuẩn bị release                          | cắt từ `develop`      |

**Không bao giờ commit thẳng vào `main`.** Hook cục bộ sẽ chặn; GitHub branch protection chặn phía server.

### Vòng đời một tính năng

```bash
git checkout develop && git pull
git checkout -b feature/ten-tinh-nang
# … code …
git commit -m "feat(scope): mô tả"
git push -u origin feature/ten-tinh-nang
# Mở Pull Request: base = develop
```

## 3. Quy ước commit

`type(scope): mô tả` — type ∈ `feat|fix|docs|refactor|test|chore|ci`.

## 4. Chạy kiểm thử trước khi mở PR

```bash
# Frontend
cd frontend && npm run lint && npm run test:run && npm run build
# Backend
pytest backend/tests
```

CI (GitHub Actions) sẽ chạy lại các bước này; PR phải **xanh** mới được merge.

## 5. Bật Branch Protection trên GitHub (làm 1 lần, cần quyền admin repo)

> Vì máy hiện không có `gh` CLI, làm thủ công qua web:

1. GitHub → repo → **Settings → Branches → Add branch ruleset / Add rule**.
2. Branch name pattern: `main`.
3. Bật:
   - ☑ **Require a pull request before merging** (Required approvals ≥ 1).
   - ☑ **Require status checks to pass** → chọn `frontend` và `backend` (xuất hiện sau lần CI chạy đầu tiên).
   - ☑ **Require branches to be up to date before merging**.
   - ☑ (khuyến nghị) **Require linear history**, **Do not allow bypassing**, chặn **force push** + **deletion**.
4. Lặp lại với pattern `develop` (mức nhẹ: yêu cầu status checks, không bắt buộc approve).

Nếu sau này cài `gh` và `gh auth login`, có thể tự động hoá bằng `gh api`.
