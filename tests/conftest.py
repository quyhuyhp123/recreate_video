"""Chạy test trên thư mục dữ liệu tạm — không ghi vào data/ và data/jobs.json thật của người dùng."""
from __future__ import annotations

import os
import tempfile

# Phải đặt TRƯỚC khi bất kỳ test nào import `app.*` (app.config đọc biến này lúc import)
os.environ.setdefault("DANCESWAP_DATA_DIR", tempfile.mkdtemp(prefix="danceswap_test_data_"))
