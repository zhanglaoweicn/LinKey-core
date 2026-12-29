# LinKey 分段成片审课

在本目录运行。仅适用于受信任的本地 960×540、30 fps 斜面分段导出，要求每幕 frames 已包含配音留白。保留对应的 lesson-spec.json、voice.ts、Lesson.tsx、kit.tsx、figures.tsx、china_outline.json、lesson.html 和按零起始序号命名的 part0.mp4 等原始视频分片。分片必须属于该导出。修复会执行本地模板，请勿使用外部不可信工程。

1. 运行 LinKey 自带 Python 的 film_review.py original.mp4 original audit --send-to-ark。需配置 AgentPlan，设置 DEEPTUTOR_HOME、PYTHONPATH，准备 FFmpeg、ffprobe。明确授权后才可发送真实截图、对应场景参数、讲稿和审课指令。此版本每句话抽两帧，一次请求，适用于短课。失败时不要视为通过。
2. 使用含 Playwright 的 Python 运行 film_repair.py original.mp4 original audit/report.json pass1。需要 Chrome、Node 和 remotion 目录的依赖。输出目录必须尚不存在。使用 SHA-256 匹配成片和课件，再校验帧号、场景与讲稿。仅支持斜面末速度同步和第二步加速度代入，其他意见留待核查。只重渲染选中幕，按原顺序拼接并复制原音轨。原片保持不变。
3. 运行 film_review.py pass1/candidate.mp4 pass1/bundle audit2 --send-to-ark。复核新增问题和证据。如有可修项，可继续用 pass1/candidate.mp4、pass1/bundle、audit2/report.json 作为下一轮输入。保留候选版本，逐条核验再发布。抽帧不能证明全程正确，未直接分析声音。

## 正式 MP4 导出

在课件导出区勾选“方舟自动审课与修复”后导出。普通导出不调用审课模型。审课模式发送课件对应的场景参数、讲稿和截图至内置火山方舟 AgentPlan。仅在可外发时使用。需要 Chrome 或 Edge、FFmpeg、FFprobe、Node 及已配置的视觉模型。

调用现有 POST 导出接口，查询参数 review=ark，可和 version 同用。后台调用 mp4_export.render(..., review_ark=True)。工作目录应为新的临时目录。30 fps 时间轴每两个源帧采集一次，15 fps 成片每句检查中间和接近结尾两处。最多 24 句，最多三轮。用户取消后不再启动下一轮。请求失败或校验失败不会标记通过。用户原始课件保持不变。

- export_quality.py 读取受信播放器的 DOM 数值，独立计算光滑斜面的重力分量、支持力、加速度、速度和位移。中文讲稿检查限于含明确单位的简单数值，不能代替听音或完整语义判断。
- 只允许有对应场景及真实采样帧的预设修改。支持字幕空间调整、受力图例、分步板书、演示时间和位移比例尺等。缓存未改场景图像，使用原配音重新编码。未支持的问题留待人工复核，不执行模型代码。
- 按本地问题数、严重问题数和总记录数择优。新本地错误、严重问题数增加或排名未改善时保留上一版。质量状态在响应头 X-LinKey-Quality 和 X-LinKey-Rounds 中返回。clear 和 repaired 仅代表抽样未发现遗留问题，check 需要复核。HTTP 下载结束后临时工作目录自动清理。

## 平抛与自由落体对照实验

生成器根据 flight / projectile 合约输出参数和逐拍动作。每个 experiment 标识一组实验。height 为同一发射高度，speed 为平抛初速度，mass 为单球质量，g 为重力加速度，times 是实验开始后的绝对秒数。支持 2 至 4 个时间点，重复值代表停留。时间不得倒退或越过落地时刻。空气阻力忽略，地面为零势能面，终点取触地前极限。

同一编号的各幕沿用相同参数、颜色和空间比例。flight.connect 依次建立 start、end、previous 和 history。即使中间切换到另一个实验也会按编号恢复，渲染不依赖播放顺序。参数冲突或倒退时停止导出。通过 velocity、board、energy 可联动速度、位移和机械能。受力示意用空中位置，不把触地后视为自由落体。

审课时逐点验算水平位移、竖直下落、竖直速度、能量守恒、幕间时钟和讲解目标。允许的局部修改包括等高线、上幕轨迹、聚焦讲解、标题延后揭晓、重力图示和提前定格。未讲解能量时可收起能量条，计算仍保留。普通导出不请求云端评价。

方舟对知识递进、认知负荷控制、视觉引导和讲解同步按 1 至 5 分评价，均为高分更好。每项必须给出有效采样帧号及理由。任一维度下降超过 1 分时保留前版。导出响应的 X-LinKey-Teaching 按上述顺序给出选中版本的分数。分数是模型对教学呈现的判断，不代表学生学习增益。批量自动验证时请在临时目录清理前保存 quality.json、各轮 audit/report.json 及 observed.json。

## 碰撞实验与教学导演

momentum / collision 表示光滑水平轨道上的完全非弹性碰撞。甲车向右，乙车静止，初始净间距为甲车一秒路程，1 s 时粘合。质量 m1、m2 和速度 speed 采用 SI 单位。times 是 0 到 2 秒范围内的绝对实验时间，每拍一项，同一 experiment 不能跨幕改变质量、初速或倒放时钟。x1 与 x2 表示相对的两个接触面在轨道上的位置，接触后相等。

AI 按拍选择镜头 shot 和板书阶段 write。镜头支持 wide 全景、follow 跟随甲车、impact 特写、pair 双车跟拍。缩放和移动作用在轨道所在坐标系，固定板书、字幕与时钟。教师板书按 setup、ask、law、substitute、solve、verify 选择条件、预测、守恒式、代入、求解和验算。生成器只输出动作名和物理数据，公式及结果由组件计算。ChalkBoard 使用带进度的文字遮罩、粉笔笔尖、下划线和圈画，未模拟逐字真实笔顺。

审课联合检查真实成片、实验时钟、动量、镜头边界及板书阶段。支持提前跟拍、调整定格时机、镜头拉回、补充零动量和圈画共同速度。审课修改展示节奏，不改变物理规律。方舟返回无效教学评分或临时断线时，单轮最多尝试 3 次。失败直接报错，不判通过。

## 跨学科定量教学导演

在动画计划中填写 director，海拔气温用 lapse 配 altitude，一次函数用 linear 配 trend，弹簧伸长量与弹力大小用 spring 配 bars。每个数据点对应一拍，至少三拍，target 从 0 依次递增。每拍同时指定镜头 shot（wide、track、focus）、板书 write（rule、substitute、solve）和标注 mark（none、underline、circle、guide）。例如在第二拍使用 {"target":1,"shot":"track","write":"substitute","mark":"guide"} 让镜头跟随数据点并同步显示代入过程。

linear 和 spring 的 labels 应为从零开始的等距数值字符串，values 必须满足同一线性关系。spring 在弹性限度内使用厘米和牛顿，过原点且斜率为正。lapse 的 rate 表示每升高百米的降温量。组件根据数据生成公式，不执行模型表达式。指令不完整或数据不符合约束时保留基础动画，可检查规范化后是否存在 director 确认启用。

调用 mp4_export.render 并启用 review_ark=True，对照成片抽帧和渲染状态检查镜头、计算、定格、辅助线和跨幕参照。查看 quality.json 的 status 以及各轮 audit/report.json 核对采纳情况。抽帧评价不能替代课堂学习效果测量。
