# Mô hình hình thức — máy trạng thái duyệt tool ghi

File `approval.tla` mô tả state machine:

- `RegisterPending` chỉ khi tool `requires_approval` và `autoApprove=FALSE`
- `ExecuteWrite` **chỉ** bật khi `rid ∈ approved`
- `ExecuteRead` khi `read_only` hoặc `autoApprove`

## Chạy TLC

```bash
# Nếu có TLA+ Toolbox / tla2tools.jar:
java -jar tla2tools.jar tlc2.TLC formal/approval.tla

# Hoặc Docker:
docker run --rm -v "$PWD/formal:/formal" -w /formal \
  mcr.microsoft.com/tlaplus/tlaplus:latest \
  tlc approval.tla
```

Ngoài ra, bất biến runtime được enforce trong
`cuong_agent.permissions.gate.ApprovalGate.assert_may_execute` và
kiểm thử bằng `tests/integration/test_graph_e2e.py::test_write_never_runs_without_approval_invariant`
cùng property tests Hypothesis.
