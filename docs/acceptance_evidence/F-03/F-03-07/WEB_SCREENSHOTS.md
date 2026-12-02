# F-03-07 Web Gate C — track_strike × open_loop

## 应看到的差异

1. 侧栏大模式条「开环 · 冻结坐标」；指挥页「分配已冻结」；无 Pending
2. 开局红蓝远距侧接；先 `patrol` 搜索再 `detect` 接敌折线
3. 地图：**金色叉**为冻结瞄准点；蓝机动后红仍冲叉，不跟蓝机
4. 入包线后自动 `engage`；BDA 后 `rtb`；`adaptation` 不因再分配上升

## 截图位

- [ ] 开环模式条 + 冻结分配 + BDA
- [ ] 地图：金色叉与接敌折线（蓝已离开叉点更佳）
- [ ] 阶段含 patrol → detect → engage（或 rtb/complete）
