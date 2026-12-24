# 直播源每日测活更新 · 执行记录

## 2026-12-24 09:45
- 执行 `python build_live_list.py --probe`：候选 997 → 测活通过 724 → 归一去重限额后 374 条有效线路（15 个分组，status.json lines=389 含组头）。
- 上游失败：raw.githubusercontent.com/Qingyxiong/live-sources/main/live.m3u 连接被重置；iptv-org hk.m3u 超时（中国香港组本轮为 0）。
- CCTV-5+ 体育赛事保留 2 条线路。
- 已提交 a451fe1 并推送到 origin main 成功。首次运行时仓库缺 git 身份，已在本仓库本地配置 user.name=user.email 与历史提交作者一致（Sissi-cao <Sissi-cao@users.noreply.github.com>）。
