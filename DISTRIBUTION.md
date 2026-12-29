# LinKey 0.3.105 组合发行说明

LinKey 权利人有权许可的自有代码和修改按 [AGPL-3.0-only](LICENSE) 提供，包含相关修改与 PyMuPDF 的组合程序适用 GNU AGPL 第 3 版。原有权利人的许可、版权、专利与商标条款保留。上游 [HKUDS/DeepTutor v1.7.2](https://github.com/HKUDS/DeepTutor/tree/v1.7.2) 原代码仍按 [Apache-2.0](LICENSES/Apache-2.0.txt) 提供。已在其他条款下取得的权利不受影响。项目按现状提供，不作担保。

LinKey 改动包括教学、知识图谱、中文交互、Windows 集成和发行流程。见 [变更目录](CHANGES-LINKEY.txt)、[第三方声明](THIRD_PARTY_NOTICES.md) 和随包 LinKey-Third-Party-Notices.zip。素材与第三方独立组件不自动适用项目代码许可。用户确认自有知识卡、图标、插图和截图可公开分发。第三方品牌仅用以识别服务，不代表背书。

本快照移除私有历史、内部评审资料、外部测试 PDF 和不适用的原工作流。重建时将配套内核置于桌面端 vendor/DeepTutor，按 vendor-revision.json 核对版本。测试夹具按需由 tests/fixtures/lightrag_bridge 的生成脚本生成。分发二进制时需同时提供匹配的完整对应源码和构建、安装脚本。修改后的适用程序若支持远程网络交互，应显著地向交互用户提供免费获取相应版本完整源码的途径。

十个服务图标已替换为 LinKey 自制字母标签。视频课件使用 LinKey 自有播放器，普通 MP4 导出使用 WebView2 和 FFmpeg。
