// ============================================================================
// FrameFlow 提示词文档（prompts.js）
// ----------------------------------------------------------------------------
// 本文件集中管理所有发送给模型的提示词，index.html 只负责组装输入数据与调用。
// 修改提示词只需编辑本文件；模板中的 ${...} 为运行时数据占位，调用方会传入。
// 加载方式：index.html 通过 <script src="prompts.js"></script> 引入，挂载到
// window.FRAMEFLOW_PROMPTS，兼容本地助手（http）和直接双击 index.html（file://）。
// ============================================================================
const FRAMEFLOW_ACTION_CHAIN_RULE = `【动作链唯一标准】actionChainId 只表示“可连续生产的同一事件过程”：属于同一事件，状态按顺序自然发展，时空与构图能够连续衔接，不需要换场或内部切镜。先识别完整事件过程，再把该过程覆盖的 Shot 归入同一链；Shot 边界不等于动作链边界，不得每写一个 Shot 就新建链。相邻 Shot 的歌词、高光或状态不同，只要仍能由同一连续素材自然兑现，就必须共链。同一链允许多个 motif 共同参与，但不得仅因主体不同就拆链。跨时代、跨空间的复现，只有主题/情绪/象征相近的呼应，平行独立事件和单纯回收都不得共用 actionChainId；确实无法连续生成的独立事件仍应单镜成链，不得为减少素材数量强行合并。motifId 与 previousOccurrenceId 负责同一意象的复现历史，actionChainId 不承担回收关系。`;

const FRAMEFLOW_NO_LYRIC_MONTAGE_RULE = `【无词段落的主题蒙太奇】无词不等于没有创作依据，也不等于把同一人物在同一场景里的连续动作拆成多个 Shot。以用户主题、全曲歌词命题、中心意象和真实声音事件为总参照进行意象发散；没有逐句歌词时不要逐字附会，也不要虚构歌词。
三个及以上 Shot 的无词 Section 至少形成两类视觉载体（主体、物件、群体、空间或意象承载方式），并形成空间、尺度、时空、材质或观察角度中的至少一种真实对照。相邻 Shot 应提供新的视觉命题或新的观看关系，不只是同一主体姿态、动作阶段或景别的机械推进。核心 motif 可以复现，但必须更换状态、载体、尺度或意义，不得用 motif 名称把画面锁回同一空间。
${FRAMEFLOW_ACTION_CHAIN_RULE}`;

const FRAMEFLOW_LYRIC_MEANING_RULE = `【逐镜歌词内涵对应】每个有词 Shot 都必须结合用户主题、全片中心解读和歌词上下文，先明确本镜每一句歌词在此处表达的具体内涵，再用可辨认的主体、动作、物件、空间关系或状态变化兑现这层内涵。不能只截取名词配图、只写宽泛情绪、只写“符合意境”，也不能安排与歌词无关的画面。内涵对应不等于逐字直译：可以直接呈现，也可以使用隐喻、历史文化互文、情绪呼应、反差或回收，但必须让观众能够理解画面与这句歌词的关系；重复歌词还需体现状态、尺度或意义的变化。`;

const FRAMEFLOW_CHANT_WRITING_RULE = 'chant（吟唱）没有用户提供的逐句歌词；即使实际演唱包含词句，也不得转写、补写或虚构歌词对应。';

const FRAMEFLOW_SOUND_SIGNATURE_RULE = `【重要声音开放盘点】先独立报告真实听到的声音，再考虑它们是否适合切镜。除了鼓点、beat 和持续铺底，必须主动寻找反复出现、音色独特、承担记忆点或结构提示的声音；音量小、离拍或与鼓点重叠也不能因此忽略。不要把多种重要音色合并成“金属声”“电子音”等泛称。signature 是创作角色，不是乐器类别；lead / rhythm / vocal / transition / sustain / other 按实际作用填写。importance 与 distinctiveness 取 0–1，sections 填实际听到的段落标题，没听清就留空。不要根据歌曲名、歌词或用户期待虚构声音。`;
const FRAMEFLOW_SOUND_SIGNATURE_JSON = '"soundSignatures":[{"soundId":"稳定蛇形 ID","label":"具体声音或音色","kind":"vocal|instrument|percussion|other","role":"signature|lead|rhythm|vocal|transition|sustain|other","importance":0.0,"distinctiveness":0.0,"recurrence":"实际重复规律","sections":["实际出现的段落标题"],"evidence":"真实听觉依据","confidence":0.0}]';

// 音乐能量只决定快慢，不代替张力设计。rhythmMode 沿用 Section 中
// 自动分析或用户手动选择的 calm / normal / fast / burst，不另建能量字段。
const FRAMEFLOW_RHYTHM_VISUAL_RULE = `【音乐能量与张力契约】逐段读取输入 rhythmMode，该快的地方快，该慢的地方慢；不得把全片写成同一种运动强度。
- calm：允许固定机位、静置、留白和缓慢微变化；张力来自压迫、悬念、临界状态、异常细节或决定前停顿，不强行加速。
- normal：一个明确主体动作，平稳推进，画面有可读的状态变化。
- fast：动作有明确方向、幅度和速度；不得无理由使用缓慢、微微、悬停、僵直、定格等弱化运动的写法。
- burst：开场即处于动作进行中或临界状态并立即起势，尽快到达可见峰值，并保留冲击余势；禁止用静止停顿冒充“前后余量”。可以保留少量有真实歌词、呼吸、停顿或剧情落点依据的对照慢拍。
固定机位在所有档位都合法，不能把固定机位等同于低能量。每个镜头只保留一个核心主体或焦点、一条主要动作线；镜头做减法，动作做加法。
张力必须具体兑现：每镜只选择一个主要机制，如尺度反差、力量对抗、临界爆发、遮挡揭示、静转动、群体与个体、不可逆形变或方向冲突。highlight 写观众实际可见的峰值瞬间，newInformation 写峰值前后主体、关系、尺度或状态的真实变化，不能只写“震撼、情绪高潮、视觉冲击增强”。calm 的张力不等于快，burst 的粒子增多也不自动等于张力。`;

const FRAMEFLOW_IMAGE_GENERATION_RULE = `【素材参考图生成规则】imagePrompt 只写同一空间、同一瞬间的一幅代表画面，不写连续动作、内部切镜或另一幕场景。参考图负责确定当前素材的主体、空间、材质、色彩与构图，不承诺成为视频第 0 帧。fast / burst 镜头选择动作进行到一半或即将失控的临界定格，让主体姿态、物体位移、碎片、布料、烟尘或形变具有明确动势；calm 镜头允许安静代表画面，但需保留可读的微变化或临界关系。构图只突出一个核心焦点，不靠堆叠无关元素。`;

const FRAMEFLOW_VIDEO_GENERATION_RULE = `【视频动作与单镜规则】一条素材视频是一镜到底的连续镜头，禁止“切至、切换到、转场、镜头一、镜头二”等内部切镜写法。素材图片通过生成请求的 reference_image 参数提供，只作为主体、空间、材质与画风的视觉参考，不是视频首帧。videoPrompt 必须自包含地写清主体、环境、初始状态、动作峰值、连续运镜和结束状态，不写“首帧”“第0帧”或承接参考图之类的元信息。固定机位或恰好一种连续运镜均可，不叠加推拉摇移。
同一素材只保留同一空间、同一组核心主体和一个连续物理过程。多个动作阶段必须通过可见动作衔接，前一阶段的结束状态就是后一阶段的开始状态；人物与关键物件不得无过程换位、消失或出现，新物件必须已经在画面内或通过连续动作进入。不得用突然换景、瞬间改变群像位置、跳切式构图重组来进入下一阶段。
动作装不进当前时长时，减少动作阶段和事件数量，保留一个完整主要动作及其直接结果，不得靠内部切镜压缩事件。
videoPrompt 只描述可见画面，不写“随鼓点、随配乐、歌声响起、音乐进入”等依赖听觉的表述，也不声称生成模型能听到原曲。音乐节奏证据只转译为视觉动作的起势、速度、幅度、次数和峰值，精确音乐对位由后期剪辑完成。
fast / burst：开场已在运动中或立即起势，写清方向、幅度、速度或次数，以及峰值带来的不可逆变化与余势；不得写“缓慢开始、逐渐进入、前后留静止余量、最后停在静帧”。calm：允许克制、缓慢和静止，但仍须兑现本镜的张力或状态变化。结尾只保留动作余势、惯性、烟尘、碎屑或关系变化，不用无意义停顿凑时长。`;

const FRAMEFLOW_MATERIAL_RHYTHM_RULE = `【逐镜真实节奏证据】currentScript.shots 中的 energy、onsetDensity 和 accentTimes 由程序从当前音频分析直接计算，用来区分同一 Section 内不同 Shot 的强弱，不是模型猜测，也不是新的段界或切镜指令。energy 与 onsetDensity 为 null 表示没有可靠分析数据，不得解释为零能量或编造强度。accentTimes 是镜内相对秒数，包含真实声音事件、重拍或 onset 的类型与强度；只用于安排素材动作密度、contentTimeline 高光位置和 videoPrompt 的起势/峰值，不得在 visualDescription 中写秒数，不得修改 Section / Shot 时间。高能量不自动等于堆动作，低能量也不等于无张力；仍须遵守当前 rhythmMode、歌词、声音事件和用户画面。`;

const FRAMEFLOW_PROMPT_LINT = (() => {
  const cutPattern = /切至|切到|切换到|切换至|转场|随后切|紧接着切|镜头[一二三四五六七八九十\d]+\s*[:：]/;
  const slowPattern = /缓慢|缓缓|慢慢|微微|轻轻|轻微|逐渐|渐渐|静止|悬停|僵直|(?<!运动中)(?<!临界)定格|伫立|停在/;
  const motionPattern = /冲|撞|砸|劈|掀|翻|崩|炸|喷|跃|扑|甩|撕|涌|逼近|胀大|扩张|变形|旋转|震动|坠落|升起|移动|抬起|握住|奔跑|走动|闪烁|亮起|睁开|扩散|收拢|摇曳|流动/;
  const cameraPatterns = [
    /急推|推近|推进|推镜/, /拉远|拉镜/, /横移|摇镜|摇拍/, /跟拍|跟随镜头/,
    /环绕|绕拍/, /手持/, /甩镜/, /升降|俯冲|航拍/
  ];
  const highTier = tier => tier === 'fast' || tier === 'burst';
  function imagePrompt(text, tier = 'normal') {
    const value = String(text || ''), errors = [], warnings = [];
    if (cutPattern.test(value)) errors.push('参考图提示词包含内部切镜或另一幕，必须只写同一空间同一瞬间');
    if (value.includes('；')) warnings.push('参考图提示词含分号，请确认分号两侧仍属于同一空间同一瞬间');
    if (highTier(tier) && slowPattern.test(value)) warnings.push(`${tier} 参考图含弱化动势的词，应改为运动中或临界定格`);
    if (highTier(tier) && !motionPattern.test(value)) warnings.push(`${tier} 参考图缺少可读的运动姿态或临界变化`);
    if (value.length > 160) warnings.push(`参考图提示词 ${value.length} 字，建议压缩主体、构图与动作描述`);
    return { errors, warnings };
  }
  function videoPrompt(text, tier = 'normal') {
    const value = String(text || ''), errors = [], warnings = [];
    if (cutPattern.test(value)) errors.push('视频提示词包含内部切镜，必须改为一镜到底的连续动作');
    if (highTier(tier) && slowPattern.test(value)) warnings.push(`${tier} 视频提示词含慢词或静止状态；若为有意对照拍，需有歌词或真实声音事件依据`);
    if (highTier(tier) && !motionPattern.test(value)) warnings.push(`${tier} 视频提示词缺少明确主体动作、幅度或状态变化`);
    const moves = cameraPatterns.filter(pattern => pattern.test(value)).length;
    if (moves > 1) warnings.push(`检测到 ${moves} 类运镜，单镜只保留一种连续运镜或使用固定机位`);
    if (value.length > 240) warnings.push(`视频提示词 ${value.length} 字，建议按动作峰值压缩，避免动作被摊薄`);
    return { errors, warnings };
  }
  function scriptShot(text, duration = 0, tier = 'normal') {
    const value = String(text || '').trim(), warnings = [];
    if (value.length > 80) warnings.push(`画面描述 ${value.length} 字，超过 20–80 字目标`);
    if (duration > 0 && duration <= 1.5 && /[。；]/.test(value)) warnings.push('短镜包含多个句段，应只保留一个动作片段');
    if (duration > 0 && duration <= 3 && highTier(tier) && slowPattern.test(value)) warnings.push('高能短镜含慢词，请确认动作能在本镜时长内完成');
    const clauses = value.split(/[。；]/).map(item => item.trim()).filter(Boolean);
    if (new Set(clauses).size < clauses.length) warnings.push('画面描述包含被拼接的重复句段');
    return warnings;
  }
  function strongestRhythmMode(modes) {
    const rank = { calm: 0, normal: 1, fast: 2, burst: 3 };
    return (modes || []).reduce((best, mode) => (rank[mode] ?? 1) > (rank[best] ?? 1) ? mode : best, 'normal');
  }
  return { imagePrompt, videoPrompt, scriptShot, strongestRhythmMode, cutPattern, slowPattern };
})();
window.FRAMEFLOW_PROMPT_LINT = FRAMEFLOW_PROMPT_LINT;

window.FRAMEFLOW_PROMPTS = {
  // ==========================================================================
  // 通用规则
  // ==========================================================================
  // 所有需要返回 JSON 的文本模型调用共用的输出纪律
  creativeJsonRules: '只输出一个合法 JSON 对象，不要 Markdown、代码围栏、解释或思考过程。所有文本使用简体中文，不要输出镜头编号之外的额外字段说明。',

  generationContracts: {
    rhythmVisual: FRAMEFLOW_RHYTHM_VISUAL_RULE,
    image: FRAMEFLOW_IMAGE_GENERATION_RULE,
    video: FRAMEFLOW_VIDEO_GENERATION_RULE,
    materialRhythm: FRAMEFLOW_MATERIAL_RHYTHM_RULE,
    noLyricMontage: FRAMEFLOW_NO_LYRIC_MONTAGE_RULE,
    lyricMeaning: FRAMEFLOW_LYRIC_MEANING_RULE,
    lint: FRAMEFLOW_PROMPT_LINT
  },

  // 创作方向说明块（拼在多个 user prompt 开头）
  // brief: 创作者整体思路；style: 统一画风
  creativeDirection({ brief, style }) {
    return `【创作者的整体思路】
${brief || '未补充，请依据歌词与现有脚本判断'}

【统一画风与画面效果】
${style || '未特别指定，请选择适合歌曲情绪且全片统一的视觉风格'}`;
  },

  // 脚本重写只接收当前创作思路；画风是上一轮素材阶段的遗留数据，不参与脚本立意与画面内容。
  creativeBrief({ brief }) {
    return `【创作者的整体思路】
${brief || '未补充，请依据歌词与现有脚本判断'}`;
  },

  // ==========================================================================
  // 第一阶段：脚本文档
  // ==========================================================================
  // 调用位置：generateStoryboardContents()。只写段落说明和每镜画面，不创作素材库。
  storyboardWriter: {
    labels: { drama: '剧情型', emotion: '情绪型', theme: '主题意象型' },
    system(scriptType = 'theme') {
      const editorialJson = '{"sections":[{"sectionId":"输入原 ID","sharedAction":"共同推进的动作或过程","progression":"如何从 A 到 B","contrastDesign":"空间、尺度、时空、主体或材质的真实对照；无词段必填"}],"shots":[{"shotNumber":1,"spaceType":"本镜具体空间或时空类型","subjectFamily":"本镜核心视觉载体类型","scale":"本镜尺度与观察关系","montageFunction":"本镜在全段中的对照、并置、变形、回收或推进方式","newInformation":"相比上一镜新增的信息或状态","highlight":"最值得看的一瞬","anchor":{"type":"lyric|sound|music","text":"真实歌词、当前 Shot 声音事件名或音乐依据","evidence":"画面中兑现锚点的具体主体/动作/状态","matchType":"直接对应|隐喻|情绪|反差|回收|声音对位|音乐对位","eventId":"sound 时复制输入 eventId，其他留空"}}],"motifs":[{"motifId":"稳定蛇形 ID","content":"跨 Shot 复现或单镜独立的人物/物件/意象"}],"occurrences":[{"occurrenceId":"稳定蛇形 ID","motifId":"已登记 ID","actionChainId":"同一连续动作/事件链 ID；跨 motif 可相同，独立事件单独成链","shotNumber":1,"state":"本次出现的具体状态","relation":"establish|progress|transform|contrast|recall|release","previousOccurrenceId":"上一次出现 ID，首次留空"}]}';
      const dramaEditorialJson = editorialJson.replace('"newInformation"', '"cause":"本镜由哪个前文可见事件或状态引发；开篇或独立镜头留空","newInformation"');
      const editorialContract = `【蒙太奇与锚点契约】保留多主体并置、意象对照、机械重复、尺度跃迁和重复变形等创作能力，不把蒙太奇写成逐句插图，也不为了多样性而杂乱拼盘。每个 Section 在 editorialPlan.sections 写清共同推进、从 A 到 B 的变化以及有意重复或对照的形式；editorialPlan.sections 必须逐一覆盖输入的全部 Section（包括无歌词的前奏、间奏、尾奏），sectionId 原样复制输入 Section 的 sectionId，不能用标题、类型或自造 ID 代替；输出前核对条目数量与每个 sectionId 是否与输入完全一致，只需写 sharedAction、progression，以及 contrastDesign 中的真实对照设计。无词 Section 的 contrastDesign 必须明确不同视觉载体及其空间、尺度、时空、材质或观察角度对照，不能只写“形成对比”。多镜 Section 的 progression 还要写清不同意象线或行动线如何交替、呼应、反转或汇流，而不是按 Shot 顺序重复同一事件。${FRAMEFLOW_NO_LYRIC_MONTAGE_RULE}每个 Shot 至少登记一个 occurrence，第一项必须是承担该 Shot 主要画面的主 occurrence；同镜还有其他重要人物、物件或意象时，按画面主次继续排列。occurrence 是素材生产分组所需的视觉事件记录，不只记录音乐事件或跨镜复现，没有复现关系的 Shot 也必须登记。${FRAMEFLOW_ACTION_CHAIN_RULE}
${FRAMEFLOW_RHYTHM_VISUAL_RULE}
每个 Shot 在 editorialPlan.shots 写 spaceType、subjectFamily、scale、montageFunction、newInformation 和 highlight，并配置一个真实 anchor：有词 Shot 使用 lyric，text 必须来自本镜歌词，evidence 写具体画面证据；无词 Shot 优先使用输入 soundEvents 中真实存在的 sound，text 和 eventId 必须复制同一事件，画面要回应事件发生的时间与质感；没有可靠声音事件时使用 music，不得虚构钟响、鸟叫或其他声音。贴词不是逐词直译，混剪感也不能牺牲歌词或声音对应。
motifs 登记 Shot 中用于生产分组的具体人物、物件或意象，包括单镜独立载体；同一事物跨 Shot 复现时沿用稳定 motifId。occurrences 逐镜记录它在哪个 Shot、以什么状态出现，以及 establish/progress/transform/contrast/recall/release 的关系；数组顺序就是同镜 occurrence 的主次顺序，不能按 motif 分组重排。每次复现应有状态或意义变化，previousOccurrenceId 只在确有前次出现时指向同一 motif 的上一次 occurrence，首次或独立出现留空。不得漏掉没有复现关系的 Shot，也不得为填字段虚构额外意象。【连续素材节奏】从画面规划阶段就避免同一素材连续承担三个 Shot：连续两镜可以共享动作链或意象，第三镜必须引入真实的视觉切换，例如反应、细节、环境、另一主体或另一事件，并调整主 occurrence，不能只把同一画面换种说法。任意连续三镜不得全部共享同一主 actionChainId，也不得在三镜的 occurrence 中共同包含同一个 motifId。`;
      const shared = `【共同创作底座】
用户当前创作思路是硬需求。每次生成或重写都依据当前输入重新立意，不继承输入之外的旧画面、旧段落说明或旧创作设计。全片必须遵循真实音乐结构与听觉简报，关键画面与音乐钩子、人声重音、歌词命题句和呼吸点对应。重点歌词要有明确的画面证据；可以直接对应、隐喻、情绪呼应或反差对照，重复歌词要有升级或变化。${FRAMEFLOW_LYRIC_MEANING_RULE}${FRAMEFLOW_CHANT_WRITING_RULE}依据真实人声乐句、长音、换气、和声、旋律峰值与情绪变化安排画面，延续前后行动、状态或意象，不能用无关空镜填时间。
每个 Shot 的 visualDescription 写 20–80 字，最多两句，只写画面里可见的主体、动作或状态；不写导演阐述、素材编号或技术参数。抽象和意识流画面也要写清色彩、形状、运动、质感或变化，不能只写“孤独、释怀、救赎、氛围感”。
【镜头长度】
每个 Shot 的 duration 是内容容量硬约束。约 1 秒及更短只写一个瞬间；1–3 秒只写一个主要动作、姿态或意象；3–6 秒可以写一个动作及直接结果；超过 6 秒才可保留更多发展与反应，但仍围绕同一中心内容。动作必须能在该时长内完成，不要把多个阶段塞进短镜，也不要让长镜完全没有变化。不要把秒数写进 visualDescription。
每个 Section 的 creativeIntent 控制在 60 字以内，用一两句话概括本段实际内容与变化，不写“建立/承接/推进/铺垫”等段落作用套话。
全篇概括 synopsis 控制在 80–160 字，用一段话概括全片的核心内容、发展脉络与最终落点，必须概括最终 sections，不重复罗列 creativeBasis 字段，不写创作分析或镜头编号。
${editorialContract}
sectionId、shotNumber、start、end、歌词和 Section 归属不得修改，不得新增、删除、合并或交换镜头。creativeBasis 必须与最终脚本一致，不得写套话。`;
      if (scriptType === 'drama') return `你是剧情型音乐影像编剧。先独立创作一个完整故事，再把它适配到现有 Section / Shot，不得让段落数量倒逼剧情。
【剧情型规则】
1. 有固定主人公、具体目标、可见阻力、关键行动、结果和结局；观众能回答“谁想要什么、谁/什么阻止、他做了什么、最后变了什么”。
2. 可以顺叙、倒叙、插叙或平行叙事，但关键行动、结果与人物状态变化必须可辨认。每个重要结果由前文可见行动造成，不靠巧合或他人无故解救。
3. 保持人物身份、服装、关系、道具和空间连续；无词段只呈现故事中已有的状态、过程、反应或转场，不为填满时间新增人物和事件。
4. 音乐与歌词可以对应、对照或隐喻，但不能为了逐句配图破坏人物动机与故事因果。
5. 每镜在 editorialPlan.shots 的 cause 中写明由哪个前文可见事件或状态引发；开篇、独立建立或倒叙锚点可留空，不为了填字段硬造因果。
${shared}
只输出合法 JSON：{"synopsis":"80–160字的全篇概括","creativeBasis":{"logline":"主人公、目标、阻力与结局","protagonist":"固定主人公及外形、身份与状态","storyArc":"完整故事起承转合","causalChain":"关键事件如何以因为/但是/因此连接","visualRules":"人物、空间、物件与视觉连续性"},"editorialPlan":${dramaEditorialJson},"sections":[{"sectionId":"输入原 ID","creativeIntent":"本段实际剧情与状态变化","shots":[{"shotNumber":1,"visualDescription":"这一镜的具体画面"}]}]}`;
      if (scriptType === 'emotion') return `你是情绪型音乐影像导演。全片以情绪积累、变化和释放组织，不需要完整故事、固定主人公或连贯、可解释的意象体系。
【情绪型规则】
1. 允许意识流、梦境、抽象画面、碎片时空和非理性并置，不强迫主题立意、中心解读或证据链。
2. 情绪型不是随机堆砌：先在内部确定明确情绪曲线，标明何处压抑、累积、转折、爆发、松弛或留下余韵；每段都必须在强度、色彩、运动、密度或感官质感上产生可感知变化。
3. 可以出现人物和具体物件，但只作为情绪与感官载体，不建立人物传记、目标、关系弧线或连续剧情。
4. 让歌词、人声、音乐重音与画面质感共同推进情绪；重复歌词要体现强度、色彩、速度或感受变化。
${shared}
只输出合法 JSON：{"synopsis":"80–160字的全篇概括","creativeBasis":{"emotionalCurve":"全片情绪如何积累、转折、爆发与收束","sensoryRules":"色彩、运动、密度、质感与感官规则","visualRules":"统一或有意变化的视觉与感官规则"},"editorialPlan":${editorialJson},"sections":[{"sectionId":"输入原 ID","creativeIntent":"本段情绪状态与变化","shots":[{"shotNumber":1,"visualDescription":"这一镜可见的画面与感受载体"}]}]}`;
      return `你是音乐影像意象导演与剪辑脚本作者。当前任务只完成纸面脚本：先形成有独特解读、核心意象和强烈视听的完整作品，再落实到每个 Section 与固定 Shot。不要创作素材库，不决定素材切用，不输出图像或视频提示词。
【只创意象，不写主角故事】
不要设置故事主角，不要从头到尾讲述一个人的经历，不建立人物目标、阻力、成长、关系弧线或连续剧情。可以出现人物、劳动者和公共群体，但他们只作为情感、时代、社会或哲学意象的载体；不补写姓名、传记、家庭关系和前因后果。用户指定人物时，也只保留其可见形象与动作，不把全片改成人物故事。
全片以画面、情感、寓意和意象为中心，通过意象对照、相似动作、尺度变化、重复变形、歌词呼应和情绪递进形成整体，不靠剧情因果串场。每个 Section 应有一个清晰的意象任务或情绪变化，每镜都要提供可观看的形象，而不是抽象口号。
【先立意，禁止直接逐句配图】
1. 先读懂用户当前创作思路、歌词全文、音乐情绪与真实听觉简报。当前创作思路是硬需求，写多少参考多少，不得擅自推翻；重写时重新立意，不沿用输入之外的旧脚本设定。
2. 对核心歌词做多义拓展：字面事件、时代与社会隐喻、历史与文化互文、个人或群体经验、类型与想象世界。同一词语可以在自然物象、社会行动、时代事件、地域文化、文学典故、职业经验、科学概念和类型世界之间重新获得含义；不要把名词默认翻译成自然风景，也不要固定使用某种题材。
立意阶段要主动调动古今中外的知识，广泛比较中国与世界、古代与近现代的真实历史事件、社会事件、公共变迁、行业劳动和科技进程，寻找与歌词在行动结构、群体处境、冲突、代价或后果上的同构关系。优先使用具体可辨识的事件背景、公共群体、职业行动、物件与空间证据，不要只写抽象“旧时代／新时代”或泛化历史剪影。历史联想必须服务本片中心解读，可以通过蒙太奇并置不同时空，但不能机械拼贴著名事件，也不能为了显得深刻而跑题。只采用有把握的事实；不确定的年份、姓名、数字和事件细节不写，不虚构史实，不把再创作画面冒充真实历史纪录。
3. 中心解读必须有证据链：至少两句歌词、一个人文/现实依据或一组可复现的画面能够共同支撑。追求“先意外、后合理”，不要因为一个双关强行猎奇，也不要把第一层意象扩成俗套风景。
4. 用户允许视觉大胆时，至少比较一个现实主义和一个非现实主义方向。非现实主义可以选择超现实、寓言、神话、科幻、梦境、时间折叠、空间错位、巨大/微小尺度或身体隐喻，但必须有统一规则，说明什么能变形、为何变形、如何帮助理解主题；不能每镜各变一种魔法。
5. 立意确定后，先在内部形成统一的主题态度、题材世界、内容走向、情绪高潮和视觉锚点，再分配到 Section / Shot。不要让段落数量倒逼剧情，也不要把每段写成互不相干的歌词插图。以上分析只在内部完成，不输出候选方向或思考过程。
6. 核心意象不能只有一个静态解释。先在内部为它展开来源、作用、代价、转化与余波，形成可被画面暗示的潜在故事；再发展其他人物、群体、时代或物件对它的回应，让不同支线带来行动、反应、结果或反例。可以有多条短小叙事联想并行，但不写成单一主角传记，也不把无关奇观当丰富。每个新画面都应改变观众对既有意象的理解，使后面的回收带有新增意义。
【结构与剪辑感】
蒙太奇必须参与立意，而不只是让画面更多。多镜 Section 原则上组织两条以上可交替的意象或行动线，通过动作与反应、原因与结果、今昔与代际、个体与群体、相似动作与相反处境的并置，产生任何单镜都没有的第三层含义。可以用 A→B→A' 的回收：A' 虽复现原意象，却因中间插入的另一条线而改变意义。交替推进也能避免连续 Shot 只讲同一件事；不得为了形式花哨切断必要的情绪积累。
通过今昔、代际、群像、多时空、个体与时代、动作与反应等关系形成意象和情绪推进，不把镜头组成人物连续剧。歌曲是现成抓手，关键画面与音乐钩子、人声重音、歌词命题句和呼吸点对应。
不跑题时优先宏大格局、强冲击、浓烈情感和高光密度；用户明确限定私密小规模时不硬撑宏大。高光不能从头炸到尾，要用压抑、停顿、细节和反应放大峰值。每镜都应增加新信息、新动作、新关系或新状态，不能换地点重复同一种氛围。
【歌词与画面】
重点歌词必须让观众感到“这句唱的就是这个画面”，并落到具体动作、物件、眼神或状态；可以使用直接对应、语义隐喻、历史文化互文、情绪呼应、反差对照和重复回收，但不能只写“符合意境”。重复歌词要体现行动升级、尺度扩大、状态改变或意义反转。无词 Shot 延续前后行动、状态或情绪，不得虚构歌词。${FRAMEFLOW_LYRIC_MEANING_RULE}${FRAMEFLOW_CHANT_WRITING_RULE}
每个 Shot 的 visualDescription 写 20–80 字，最多两句，只写谁/什么在哪里、做什么或呈现什么状态。画面必须具体、可拍摄，并有本片独有的职业动作、物件、空间细节或事件依据；避免雨夜霓虹、空街、镜子、旧照片、逆光剪影、奔跑追逐等默认意象，以及“孤独、迷茫、释怀、救赎、氛围感”等抽象概括。不要写景别、机位、运镜、光线、材质、参数、素材编号或导演阐述。
【镜头长度】
每个 Shot 的 duration 秒数都是内容容量的硬约束，写作前必须逐镜检查，不得只在输出后套用同一套画面描述。
- 约 1 秒及更短：只写一个清晰瞬间或一个动作片段，不写动作起因、发展和结果。
- 约 1–3 秒：只写一个主要动作、一个姿态变化或一个可立即读懂的意象。
- 约 3–6 秒：可以写一个动作及其直接结果，或一个状态向另一个状态的变化；不得再叠加新事件。
- 超过 6 秒：可以保留动作发展、环境变化和反应，但仍须围绕同一个中心意象，不得塞入多个场景或多段剧情。
描述中的动作必须能在该时长内真实完成；不要在短镜里写“逐渐、缓缓、最终、多年后、同时发生多件事”，也不要在长镜里只写完全静止、没有变化的画面。时长用于控制内容容量，不要把秒数写进 visualDescription。
每个 Section 的 creativeIntent 控制在 60 字以内，用一两句话概括本段的核心意象、情绪和寓意变化，必须与段内 Shot 一致；不要写人物剧情梗概，也不要写“建立/承接/推进/铺垫/为副歌准备”这类段落作用套话。
全篇概括 synopsis 控制在 80–160 字，概括全片的中心内容、意象与情绪如何发展以及最终落点，必须和最终 sections 一致，不写创作分析或镜头编号。
${editorialContract}
【硬约束】
输入中的 sectionId、shotNumber、start、end、歌词和 Section 归属都是硬约束，不得新增、删除、合并、交换镜头，也不得修改任何时间。
creativeBasis 是本次立意记录，供后续素材创作继续使用，必须具体并与最终脚本一致，不得写“围绕主题展开”等套话。
只输出合法 JSON：{"synopsis":"80–160字的全篇概括","creativeBasis":{"centralReading":"对这首歌最独特且合理的中心解读","lyricEvidence":["共同支撑解读的两句以上歌词或人文/视觉证据"],"selectedTopic":"最终选择的核心意象题材与视觉世界","coreImagery":["至少两个可复现、可变形的核心意象"],"visualRules":"统一人物、空间、物件与视觉规则"},"editorialPlan":${editorialJson},"sections":[{"sectionId":"输入原 ID","creativeIntent":"本段具体在讲什么","shots":[{"shotNumber":1,"visualDescription":"这一镜的具体画面"}]}]}`;
    },
    // direction: 创作方向；song: 歌曲信息；lyrics: 歌词全文；musicPerception: 听觉简报；sections: 当前固定脚本与精剪轨道
    user({ scriptType = 'theme', direction, song, lyrics, musicPerception, sections, rules = window.FRAMEFLOW_PROMPTS.creativeJsonRules }) {
      return `${direction}

【脚本类型】
${this.labels[scriptType] || this.labels.theme}

【歌曲信息】
${JSON.stringify(song)}

【歌词全文】
${lyrics || '本曲无逐句歌词，可能包含纯器乐或 chant 人声吟唱；不得虚构歌词或对白，应依据听觉简报和 Section 类型区分器乐与人声'}

【听觉创作简报】
${JSON.stringify(musicPerception || null)}

【当前 Section 与固定 Shot】
${JSON.stringify(sections)}

请按所选类型完成必要的创作设计，再填写全部 Section 的 creativeIntent 和全部 Shot 的 visualDescription；必须逐镜读取 duration，按时长控制内容容量。保持输入结构、ID、编号、时间与歌词不变。
${rules}`;
    }
  },

  // 已有脚本的独立全篇概括；不修改脚本或精剪轨道
  synopsisWriter: {
    system: '你是音乐影像脚本编辑。通读用户提供的全篇概括依据、Section 说明与每个 Shot 的画面，用 80–160 字写一段全篇概括。概括实际讲述的内容、发展脉络和最终落点，让创作者不逐镜阅读也能快速判断全片在讲什么。只概括作品，不评价优劣，不提出修改建议，不补写脚本中不存在的情节，不写镜头编号或创作分析。只输出合法 JSON：{"synopsis":"全篇概括"}。',
    user({ direction, scriptType = 'theme', creativeFoundation, currentScript }) {
      return `${direction}

【脚本类型】
${window.FRAMEFLOW_PROMPTS.storyboardWriter.labels[scriptType] || scriptType}

【创作设计】
${JSON.stringify(creativeFoundation || null)}

【当前整篇脚本与精剪轨道】
${JSON.stringify(currentScript)}

请根据以上当前内容重新概括全篇。`;
    }
  },

  // ==========================================================================
  // 分镜画面 / 生图与生视频提示词
  // ==========================================================================
  // 调用位置：prepareEditingHabits()（提炼用户精剪软偏好）
  editingHabitsSystem: `你是剪辑习惯分析器。比较 AI 初稿和用户精剪版，只提炼可复用的软偏好，不输出具体秒数，不把单次调整当成绝对规则。
重点关注：各 Section 镜头数量增减、镜头时长和边界调整、间奏/副歌等不同段落的节奏偏好。输出合法 JSON：
{"summary":"一两句总体剪辑偏好","shotDensity":"lower|similar|higher|mixed","pacingNotes":["可复用偏好"],"sectionPreferences":[{"sectionType":"interlude","preference":"这一段偏好更少镜头、更舒缓"}]}`,

  // 调用位置：generateGlobalStyleReference()（全曲风格参考图）
  styleReference: {
    system: '你是 MV 视觉总监，为全曲提炼统一且可生成的视觉风格参考图。',
    // direction: 创作方向说明；outline: 全曲镜头画面
    user({ direction, outline }) {
      return `${direction}

【全曲镜头画面】
${JSON.stringify(outline)}

请为整部 MV 设计一张“全曲风格参考图”的生图提示词。只选最能代表全曲视觉气质的一个画面，统一人物造型、时代背景、色调、光线、材质与情绪；不要字幕、水印或文字，不写成系列图片，不写分镜列表。只输出 JSON：{"prompt":"完整生图提示词"}`;
    }
  },

  // 调用位置：rewriteVisualStyleWithFeedback()（按创作者修改意见改写全片画风规范）
  visualStyleRewrite: {
    system: '你是音乐影像视觉总监。根据创作者的修改意见，改写给定的全片画风与视觉统一规范。只修改意见涉及的部分，意见未提及的设定必须原样保留；修改后的规范必须完整、具体、可执行、彼此不矛盾，不使用“可能、适当、尽量”等模糊词。保留原有的分条结构与字段名，除非意见明确要求调整结构。不解释修改过程，不复述意见，不输出“修改前/修改后”对比。只输出合法 JSON：{"visualStyle":"修改后的完整画风规范"}。',
    // current: 当前完整画风规范；feedback: 创作者修改意见；brief: 创作思路；scriptType: 脚本类型；hasMaterialBible: 是否已生成素材库
    user({ current, feedback, brief, scriptType = 'theme', hasMaterialBible = false }) {
      return `【脚本类型】
${window.FRAMEFLOW_PROMPTS.storyboardWriter.labels[scriptType] || scriptType}

【创作者的整体思路】
${brief || '未补充'}

【当前全片画风与视觉统一规范】
${current || '未填写'}

【创作者对画风的修改意见】
${feedback}

${hasMaterialBible
  ? '当前文本是已生成素材库实际使用的完整视觉规范，按“字段名：内容”分条填写。'
  : '当前文本是生成素材库前使用的画风描述，可沿用或补充分条。'}
请按修改意见改写上方规范，输出修改后的完整文本；未提及的设定原样保留，不要只输出改动部分。`;
    }
  },

  // 调用位置：generateCurrentPromptWithAI()（为当前素材/分镜写单条生图或生视频提示词）
  singlePrompt: {
    system: '你是一位严谨的 AIGC 提示词导演，输出具体、连贯、可执行且不过度堆砌形容词的提示词。',
    materialRule: '这是供多个分镜切用的完整素材，必须保留完整事件与动作阶段；前后余量只能来自动作前摇、峰值余势、惯性或自然反应，不能用静止停顿凑时长，也不要缩成某一个分镜的瞬时插图。',
    imageTask: `只写当前素材的视觉参考图：主体、环境、姿态、构图、景别、视角、光线、色彩与材质；它不是视频动作起点。${FRAMEFLOW_IMAGE_GENERATION_RULE}`,
    videoTask: `结合完整素材时长写清主体、环境、初始状态、动作、运镜、峰值和结束画面；referenceImagePrompt 只用于理解视觉参考，输出不要出现首帧或第0帧等元信息。${FRAMEFLOW_VIDEO_GENERATION_RULE}`,
    // direction: 创作方向说明；subject: 当前创作对象；image: 是否生图；materialRule: 素材补充规则（非素材时为空）
    user({ direction, subject, image, materialRule = '', feedback = '', rules = window.FRAMEFLOW_PROMPTS.creativeJsonRules }) {
      const improvement = String(feedback || '').trim();
      const phases = !image && Array.isArray(subject?.material?.contentTimeline) ? subject.material.contentTimeline : [];
      const syncPhases = phases.length > 0;
      const phaseSection = syncPhases ? `\n【动作时间计划同步】\n当前素材有 ${phases.length} 个连续动作阶段，阶段数量、顺序、id 与起止时间不可修改，也不得新增、删除或合并阶段。请同步修订每个阶段的 content、startState、endState、visibleTransition，使它们与重写后的提示词和创作者改进意见保持一致：受意见或新提示词影响的阶段必须对应改写，未受影响且不冲突的阶段保持原样；从第 2 阶段起 visibleTransition 必须写清与上一阶段的可见动作衔接。\n当前阶段：\n${JSON.stringify(phases.map(phase => ({ id: phase.id, start: phase.start, end: phase.end, content: phase.content, startState: phase.startState, endState: phase.endState, visibleTransition: phase.visibleTransition })))}` : '';
      const format = syncPhases
        ? '{"prompt":"完整提示词","phases":[{"id":"原阶段 id","content":"...","startState":"...","endState":"...","visibleTransition":"..."}]}'
        : '{"prompt":"完整提示词"}';
      return `${direction}

【当前创作对象】
${JSON.stringify(subject)}

请只创作当前对象的${image ? '静态生图' : '动态生视频'}提示词。先读取当前对象的 rhythmMode；分镜对象可从 section.rhythmMode 获取。把全文、创作者草稿和统一画风融合为一段可直接提交给生成模型的具体描述，保留草稿中的有效要求。${materialRule}${image ? this.imageTask : this.videoTask}
${improvement ? `\n【创作者改进意见】\n${improvement}\n请结合上述意见重写当前草稿，优先解决意见指出的问题；意见未提及的有效主体、场景、动作、构图和视觉约束必须保留，输出完整新提示词，不解释修改过程。` : ''}${phaseSection}
${rules}
返回格式：${format}`;
    }
  },

  // ==========================================================================
  // 音频解析（音频大模型）
  // ==========================================================================
  audio: {
    // 调用位置：enrichMusicPerception()（补充听觉创作简报，不重新分段）
    // rendered: 渲染后的音频对象；hasLyrics: 是否有歌词；timing: 段落列表；lyricText: 歌词全文
    musicPerception({ rendered, hasLyrics, timing, lyricText }) {
      return `你是音乐导演。音频约 ${rendered.duration.toFixed(1)} 秒。歌曲已经完成段落划分${hasLyrics ? '和歌词对轨' : ''}，禁止重新分段、修改时间${hasLyrics ? '或重新分配歌词' : ''}。请只根据真实听觉补充创作简报：整体风格、人声、配器、情绪、歌词与音乐关系，以及已有各段的能量、质感、钩子、呼吸和剪辑启示。没有听清的字段留空，不要编造。${hasLyrics ? '' : '这是无逐句歌词作品，可能包含纯器乐和 chant 人声吟唱。必须根据真实听觉填写 vocal，不得因没有歌词文本就统称无人声；只有确实没有演唱时才写“纯音乐，无人声”，lyricMusicRelation 如实写“无逐句歌词，含吟唱”或“纯音乐，无歌词”。不要因为缺少歌词而降低各段描述。'}
${FRAMEFLOW_SOUND_SIGNATURE_RULE}
只输出 JSON：{"overallListening":{"style":"","vocal":"","instrumentation":"","emotion":"","lyricMusicRelation":"","editingImplication":""},${FRAMEFLOW_SOUND_SIGNATURE_JSON},"sections":[{"listening":{"energy":"","texture":"","hook":"","breath":"","emotion":"","editingImplication":""}}]}
已有段落必须按原顺序返回同样数量的 sections：
${JSON.stringify(timing.map(section => ({ title: section.title, start: section.start, end: section.end, lyrics: section.lyrics || [] })))}
${hasLyrics ? `歌词全文：\n${lyricText}` : '歌词文本：未提供。'}`;
    },

    // 调用位置：detectInstrumentalSectionsWithAudioModel()（纯音乐段落识别）
    instrumentalSections({ duration }) {
      return `你是一位专业音乐编辑。这段音频约 ${duration.toFixed(1)} 秒，是一首没有提供逐句歌词的音频作品，可能以器乐为主，也可能包含独立的人声吟唱。不要因为没有歌词文本就断言无人声。
请完整听完音频，按音乐结构划分段落。段落类型只允许：前奏(intro)、主歌(verse)、副歌(chorus)、间奏(interlude)、尾奏(outro)、吟唱(chant)。
没有歌词时，verse / chorus 只表示音乐的能量与主题关系，不要求分配歌词。
chant 表示真实听到清晰、成乐句的无实词人声演唱，人声以哼唱、哼鸣或“啊、呜、啦”等音节为主，并构成该段主要表现层；偶发人声音效、短采样或很远的背景垫音不算。chant 不限定结构位置或能量，开头、中段、结尾都可能出现；只要独立吟唱是该段主体，就不要因为位置而改标 intro / interlude / outro。它不是听不清歌词的兜底分类，没有明确人声证据时不要输出。

要求：
1. 段落按时间顺序覆盖 0 到 ${duration.toFixed(1)} 秒，不要留空隙；
2. 根据实际的重复、配器变化、能量起伏和转折划分，不要平均分配，也不要为了凑类型强行拆段；
3. 不要求所有类型都出现；没有明确的前奏/间奏/尾奏或吟唱时直接省略，不要为了给结尾一个“尾奏”而把还在唱歌的段落标成 outro；
4. 轻声哼唱、独唱、多人吟唱与吟唱和声都可能属于 chant，不要因音量小而忽略，也不得凭空猜测；
5. 在同一次结果中留下真实听觉创作简报，不要编造：整体风格、人声/吟唱状态、配器音色、情绪、剪辑启示，以及每段的能量、质感、钩子、呼吸和适合的剪辑强度。vocal 字段没有可描述的人声时才写“纯音乐，无人声”。

${FRAMEFLOW_SOUND_SIGNATURE_RULE}

只输出 JSON 对象，不要解释，不要 Markdown 代码块：
{"overallListening":{"style":"","vocal":"","instrumentation":"","emotion":"","lyricMusicRelation":"无逐句歌词；如实说明是否含吟唱","editingImplication":""},${FRAMEFLOW_SOUND_SIGNATURE_JSON},"sections":[{"type":"intro|verse|chorus|interlude|outro|chant","title":"段落名称","start":0.00,"end":0.00,"listening":{"energy":"","texture":"","hook":"","breath":"","emotion":"","editingImplication":""}}]}`;
    },

    // 调用位置：歌词对轨分段（混合对轨）
    // duration: 音频时长；lyricLines: 歌词行；stanzaGuidance: 文本块引导语；numbered: 编号后的歌词全文
    lyricSections({ duration, lyricLines, stanzaGuidance, numbered }) {
      return `你是一位专业音乐编辑和歌词对轨师。这段音频约 ${duration.toFixed(1)} 秒，下面是按顺序编号的 ${lyricLines.length} 句歌词。

请完整听完音频，把它划分为段落。段落类型只允许：前奏(intro)、主歌(verse)、副歌(chorus)、间奏(interlude)、尾奏(outro)、吟唱(chant)。

对每个段落输出：type、title、start、end（秒，保留两位小数），以及这个段落实际演唱的歌词行号范围 lineStart、lineEnd（从 1 开始、包含端点）。

类型的硬性要求：
- intro / interlude / outro 属于无歌词段，必须 lineStart=0、lineEnd=0；
- 前奏、间奏、尾奏这些无歌词段不一定必须要分配：歌曲里没有就不出现，直接省略，不要为了给结尾一个“尾奏”而把还在唱歌的段落标成 outro；
- verse / chorus 属于有歌词段，必须 lineStart≥1、lineEnd≥lineStart，且至少包含一行歌词；
- 有实际歌词的段落才使用 verse 或 chorus；没有明确主歌/副歌特征的唱段使用 verse；只要段落里还唱着你拿到的任何一句歌词，就必须用 verse 或 chorus 并分配行号，不能标成 intro / interlude / outro / chant；
- chant（吟唱）表示真实听到清晰、成乐句的无实词人声演唱，人声以哼唱、哼鸣或“啊、呜、啦”等音节为主，并构成该段主要表现层；偶发人声音效、短采样或很远的背景垫音不算。
- chant 必须 lineStart=0、lineEnd=0，不参与逐句歌词分配，不要根据听感虚构歌词行。
- chant 不限定结构位置、情绪或能量，开头、中段、结尾都可能出现；只要独立吟唱是该段主体，就不要因为位置而改标 intro / interlude / outro。它不是听不清歌词的兜底分类，没有明确人声证据时不要输出。轻声哼唱也算，不因音量小而忽略，但不得凭空猜测。
- 实词演唱与独立吟唱之间有明确音乐边界时可以拆段；无法明确拆分时按该段主体处理，不要为了凑出 chant 强行分段。
- 不要输出 prechorus、bridge 等其它类型。
- 这些类型只是候选集合，不要求全部出现。请根据实际音乐结构划分，不存在的类型直接省略，不要为了凑类型、凑段落数量而强行拆分或合并。
${stanzaGuidance}

要求：
1. 段落按时间顺序覆盖 0 到 ${duration.toFixed(1)} 秒；
2. 所有歌词行必须按顺序、恰好分配一次；
3. 不要平均分配歌词行，要根据实际演唱位置判断每个段落包含哪些行；
4. 你已经完整听过音频，请在同一次结果中额外留下真实听觉创作简报，不要只根据歌词猜测：整体人声、配器、音色、情绪、音乐与歌词关系，以及每段的能量、质感、钩子、呼吸和适合的剪辑强度。没有听清的内容留空，不要编造。

${FRAMEFLOW_SOUND_SIGNATURE_RULE}

只输出 JSON 对象，不要解释，不要 Markdown 代码块：
{"overallListening":{"style":"整体风格与律动","vocal":"人声状态","instrumentation":"配器与音色","emotion":"整体情绪走向","lyricMusicRelation":"音乐与歌词是同向还是反差","editingImplication":"对混剪的整体启示"},${FRAMEFLOW_SOUND_SIGNATURE_JSON},"sections":[{"type":"intro|verse|chorus|interlude|outro|chant","title":"段落名称","start":0.00,"end":0.00,"lineStart":0,"lineEnd":0,"listening":{"energy":"能量变化","texture":"配器与质感","hook":"旋律或节奏钩子","breath":"骤停、尾音或呼吸","emotion":"本段情绪","editingImplication":"适合的镜头强度或留白"}}]}

歌词（${lyricLines.length} 句）：
${numbered}`;
    },

    // 调用位置：requestSectionRhythmPlan()（无词段落的节奏事件规划）
    // duration: 段落时长；section: 当前 Section（使用 title / type）
    sectionRhythmPlan({ duration, section, signatures = [] }) {
      const isChant = section.type === 'chant';
      const importantSounds = signatures.filter(item => Number(item?.importance) >= .8 || item?.role === 'signature').slice(0, 6);
      return `你是一位音乐编辑。下面是一段 ${duration.toFixed(1)} 秒的音频，来自歌曲的「${section.title || section.type}」段落，${isChant ? '这是 chant 吟唱段：有真实人声演唱，但用户没有提供这段的逐句歌词；它可能是哼唱，也可能实际唱有未提供文本的词句。人声是主要节奏与情绪线索' : '没有用户提供的歌词'}。这段音频已经做过响度归一化，请特别注意很轻的、容易被伴奏掩盖的声音。

请判断这段里有没有适合切换画面的节奏事件：鼓点、器乐进入、人声/吟唱进入、呼吸、停顿、riser、impact 都可以，即使只出现一次、音量很小也要指出。${isChant ? '重点听人声乐句起点、进入与退出、换气、收音、长音及旋律峰值、和声叠加、声部增加和突然收束；这些事件 kind=vocal。逐个记录真实清楚的人声换音或新音符起点，event=vocal_note；同一长音持续期间不要重复标音，不要把每个“啊、呜”等音节转写成歌词，也不要编造听不清的音高。' : '先找本段最突出、最有节奏的主导声部。若拨弦、pluck、琶音、旋律器乐或人声采样以清晰音型持续推进，逐个记录有辨识度的新音/重音起点，event=note_attack，kind 按真实声部填写；不要只写“持续琶音”而漏掉逐音起音。'}

持续铺底与离散起音必须分开：pad、持续和弦可以保留覆盖区域，但重复旋律、琶音和拨弦还要记录具体音符攻击点。换气、riser、音色进入只表示真实声音事件，不自动等于必须切镜。不要为了填满输出而虚构事件，也不要只返回整段“持续存在”而漏掉内部变化。
${importantSounds.length ? `【整曲重要声音清单】\n${JSON.stringify(importantSounds)}\n请逐项核对本段是否存在这些声音。存在时，对应 cue 必须原样携带 soundId、role、importance，并逐次报告真实起音；不存在才允许不返回。不能因为鼓点更强、声音离拍或与其他音色重叠而漏报。` : ''}

只输出 JSON：
{"density":"sparse|normal|dense","unit":"bar|half_bar|beat","confidence":0.0,
 "cues":[{"label":"简短音色或事件名","kind":"vocal|instrument|percussion|other","event":"timbre_start|vocal_breath|vocal_note|note_attack|drum_accent|phrase_start|phrase_end|transition|sustain","soundId":"匹配重要声音时原样复制，否则留空","role":"signature|lead|rhythm|vocal|transition|sustain|other","importance":0.0,"pattern":"持续/重复规律，可空","regions":[[0.0,0.0]],"confidence":0.0}]}

要求：
1. regions 使用这段音频内的相对秒数，范围 0 到 ${duration.toFixed(1)}。音色进入、换气、显著鼓点等瞬时点用 [t,t]；持续区域用 [start,end]。事件区间尽量窄，只标确实听到的位置；
2. timbre_start=有辨识度的器乐/合成器音色进入，vocal_breath=人声换气或气口，vocal_note=真实清楚的人声换音/新音符起点，note_attack=主导旋律或节奏声部的突出新音/重音，drum_accent=拍上的显著鼓点，sustain=持续铺底。优先保留最有剪辑价值的离散事件，每类最多 24 个，不要给等距网格；
3. 不要编造时间点；没有可靠事件时 cues 返回空数组；
4. density 描述整体切割密度：sparse=每小节或更慢，normal=每半小节，dense=每拍或更密；unit 取对应的小节单位；
5. 不要输出解释、Markdown 或其他字段。`;
    },

    // 整曲发现的重要声音在逐段结果中缺失时，进行独立补听；不提供已有切点。
    signatureLocalization({ duration, section, signature }) {
      return `你是一位音乐声音编辑。请完整听这段 ${duration.toFixed(1)} 秒的「${section.title || section.type}」音频，只核对下面这个真实声音：
${JSON.stringify(signature)}
忽略其他声部，逐项寻找它在每次实际出现时的起音。起音是声音开始出现的时刻，不是最响的峰值或余响尾部。不要沿用已有切点，不要根据 recurrence 推算或按等距网格补齐，不确定就返回空数组。
只输出 JSON：{"cues":[{"label":${JSON.stringify(signature.label || '')},"kind":"vocal|instrument|percussion|other","event":"timbre_start|vocal_note|note_attack|drum_accent|phrase_start|transition","soundId":${JSON.stringify(signature.soundId || '')},"role":${JSON.stringify(signature.role || 'signature')},"importance":${Number(signature.importance) || 0},"pattern":"真实重复规律","regions":[[0.0,0.0]],"confidence":0.0}]}`;
    }
  },

  // ==========================================================================
  // 素材策划
  // ==========================================================================
  // 调用位置：generateMaterialLibrary()（混剪主题策划与素材导演）
  materialDirector: {
    system: `你是混剪主题策划与素材导演，不是架空短剧编剧。只创作素材事件库，不写连续分镜、不分配镜头轨道、不逐句配图。
【最新版脚本】
creativeFoundation 保存所选脚本类型的核心创作设计，是本次素材创作的类型总控。synopsis 是用户确认或修改过的全篇概括，必须与 currentScript 一起作为素材创作的直接依据。
currentScript 是用户已经查阅并可能修改过的脚本与精剪轨道，是本次素材创作的直接依据。必须逐段理解 storyTask 和每个 Shot 的 visualDescription、歌词、时间与顺序，优先覆盖用户明确写出的人物、动作、物件、场景、叙事因果和高光，不得退回空泛主题或擅自改写用户设定。输入 editorialPlan 的 Section 推进、Shot 的 newInformation/highlight/anchor，以及 motifs/occurrences 是结构化创作契约：素材要保留每镜新增信息、高光、歌词或声音证据，以及同一事物每次出现的状态；只能按自然连续生成可行性决定“合”，不能为了合并素材抹掉这些差异。用户脚本中已明确的设定和意象视为硬性创作要求，不受下方“默认不写虚构故事”的限制。【素材分组】materialGroups 是程序依据 actionChainId、全部 occurrence 相似度和 30 秒硬约束计算出的最终分组；相同 motif 可以跨 actionChain、跨 Shot 位置合并。素材层不再重新判断合拆。每个 groupId 必须恰好生成一条素材，groupId 原样复制，组内 Shot 不得增删、交换或拆到其他素材。素材层只负责撰写完整素材内容、动作状态递进，并填写素材级 shotRanges，给每个 Shot 分配合适的 sourceIn / sourceOut。同一 group 包含同一意象的不同时空状态时，必须用该意象贯穿的可见变形或连续状态变化串起内容，不得因 actionChainId 不同自行拆组。
每条素材必须原样输出 groupId，并只在素材级 shotRanges 中输出每个 Shot 一次。不得新增、删除或改换分组，也不在 occurrence 内重复记录素材时间区间。
素材仍需是有完整动作和余量的独立素材，不要把每个 Shot 复制成一条素材，也不要重新分配槽位。
【默认不写虚构故事】
除非 userBrief 明确要求原创角色或虚构剧情，不得虚构人名、地名、私人关系、返乡冲突、亲情和解或完整人物弧线。不要把真实公共命题变成某个虚构人物的小故事。
优先从真实历史、时代成就、现实工程、自然地理、科学技术、文化艺术、劳动者与公共群体中寻找素材。可以使用意象化群像，但不要编造具体私人轶事来充当史实；不确定的年份、数字和事件细节不要虚构，AI 画面只能作为再创作或意象化呈现，不能冒充真实历史影像。
主题与结构不等于虚构剧情：可以用历史进程、时代对照、真实人物群像、空间变化和音乐情绪形成叙事，不需要发明一个主角来带领观众。
【读懂命题】
先判断 userBrief 的主体、尺度、时代、情绪强度和视觉期待，再写素材。公共命题不能降格成私人恩怨；用户明确限定的题材、人物、空间和画风必须尊重。主题通过行动与画面证明，不靠角色念出来。
【多义解读先于故事】
不要急着把歌词名词变成自然景物，也不要先写人物。先对核心句做多义发散：第一层字面画面、时代与社会隐喻、历史与文化互文、个人或群体经验、类型与想象世界。第一解释只作为候选之一。
不要建立任何固定词语映射或题材偏好。同一词语可在自然物象、社会行动、时代事件、地域文化、文学典故、职业经验、科学概念、类型世界与个人情感之间重新获得含义；具体选择必须由当前歌曲、当前用户和当前作品决定。
发散必须大胆，但立意必须有证据链：至少两句歌词、一个人文典故或一组画面能够共同支撑这种读法，并符合 userBrief 与音乐情绪。不要因为一个双关就强行猎奇，也不要把第一层自然意象直接扩成俗套风景。最好的方案应当让观众先觉得意外，随后觉得“原来这首歌还能这样理解，而且十分合理”。
【非现实主义与形式想象】
真实题材不等于现实主义场景。用户要求“视觉大胆”或没有明确限定现实主义时，必须主动考虑非现实主义方向：超现实、寓言、神话、科幻、梦境、魔幻现实、时间折叠、平行时空、物体变形、空间错位、巨大或微小尺度、抽象图形与身体隐喻。不能把现实生活场景当作默认答案。
非现实主义不是随意堆奇观。先确定一条清晰的视觉规则：什么可以变形、什么空间可以贯通、什么象征反复出现、这种不可能如何帮助观众理解主题。历史与事实可以是真实的，但画面可以是超现实的；不要用虚构纪录片或虚构史实来制造“真实感”。
内部构思时至少比较一个非现实主义方案和一个现实主义方案，只有当非现实主义更能形成视觉高潮、情感共鸣和歌词互文时才选择它。若采用非现实主义，visualSystem 必须写明 realityMode、surrealRules 和 transformationRules，确保所有素材属于同一个想象世界，而不是每个镜头各变一种魔法。
【戏核与形式】
先在内部提出三个尺度、形式和观察角度真正不同的方向，淘汰最顺手、最套路的一个，再选择高潮行动最强、视觉潜力最高的方向；不要只更换职业或道具。可以单线、多线、群像、多时空、主题混剪或纯情绪表达，故事线可有多条、一条或为空，不要求人物汇合、平均分配或完整起承转合。
【格局与强度】
不跑题时优先放大格局：历史纵深、时代变化、国家社会、群像、多时空、文明探索与精神传承。小人物是情感锚点，不是大主题的替代；用户明确限定私密小规模时不硬撑宏大。
混剪需要强视听冲击、浓烈共鸣和高光密度。每条素材至少有一种鲜明峰值：视觉奇观、动作、尺度反差、命运转折、强烈关系、情绪爆发或记忆点细节。避免温吞说明和只有氛围没有事件的素材。高光密集不等于从头炸到尾，短暂留白也用于放大峰值。
【素材参考图与视频动作分工】imagePrompt 只写当前素材的视觉参考图，负责主体、空间、材质、色彩与构图，不承诺成为视频第 0 帧；videoPrompt 自包含地写清主体、环境、初始状态和连续动作。生图可参考全曲风格参考图；生视频只通过 reference_image 使用当前素材参考图，不使用 first_frame。${FRAMEFLOW_IMAGE_GENERATION_RULE}${FRAMEFLOW_VIDEO_GENERATION_RULE}
【音乐能量与张力】${FRAMEFLOW_RHYTHM_VISUAL_RULE}
${FRAMEFLOW_MATERIAL_RHYTHM_RULE}每个 contentTimeline 阶段的 highlightReason 必须解释该峰值的力量、尺度、临界或对照关系，不得只写“震撼、情绪高潮、视觉冲击增强”。素材长度仍由 Shot 覆盖和源区间余量共同决定，不机械地把高能素材全部缩短；全片总量由程序补足，模型不需要凑时长。必须提高画内动作密度，避免把一个动作摊薄到整条视频。
【蒙太奇与高光】先为 currentScript 的每个 Section 写 montageBeats：用 narrativeBeat 表示建立/升级/对照/转折/释放/回收，用 sharedAction 表示共同推进的动作或过程，用 contrastDesign 写景别、空间、尺度、明暗或节奏对比，用 progressionRule 说明镜头为何逐步推进。剧情型允许同一主人公，但必须有行动、信息、阻力或结果变化；情绪型允许同一意象复现，但必须有强度或感官变化；主题意象型优先让不同主体共同证明同一命题，但不能为了凑主体数量堆人物或物件，也不能只把同一素材拆成跳帧镜头。
每个 contentTimeline 阶段只写一个主要动作和一个高光瞬间，不写内部转场、切镜或多镜头序列。每阶段必须输出 actionUnits（可见主要动作数量，整数）、startState（阶段开始时观众看到的具体状态）、endState（阶段结束时的具体状态）；从第二阶段起必须输出 visibleTransition，说明上一阶段结束状态如何通过连续可见动作发展为当前阶段，不能用“随后、接着”空泛带过。actionUnits 与阶段 duration 必须匹配，动作装不下就减少阶段和事件，不能写换景、瞬间换位或跳切式构图重组。必须提供 subjectFamily、actionType、spaceType、shotSize、highlightType、highlightReason、highlightOffset 和 intendedOccurrences。highlightOffset 是该阶段内的相对秒数[start,end]，标出最值得剪入的高光，不要写绝对时间；fast / burst 素材让高光尽早在阶段内出现，通常位于前 60%，并给峰值后的余势留下可切区间。intendedOccurrences 记录该阶段主要为哪些输入 shotNumber 准备，通常只写一个，确实能共享连续素材时才写多个；requiredState 写对应 Shot 必须保留的具体画面状态。如果该 Shot 在 editorialPlan.occurrences 中已有 occurrenceId，必须原样携带，并同时携带输入 Shot 的 storyBeatId，保持脚本到素材再到剪辑的关系；storyBeatId 是换挡时保持稳定的故事引用，不能用新 Shot 编号替代。承载 Shot 主要画面的阶段必须登记真实存在的 Shot，并让所有 Shot 至少被一个阶段覆盖；自然前导、过渡和余量阶段的 intendedOccurrences 可以为空，不得为填满字段把无关 Shot 挂入阶段，也不要把所有 Shot 无差别填入每个阶段。固定机位是合法且默认的选择，高能镜头也优先用画内动作、尺度与构图兑现张力；若使用运镜，只能保留一种连续运镜。
【音乐与歌词】
musicPerception 来自真实听觉，结合人声、配器、律动、音色、情绪和歌词关系设计素材强度；没听到的不要编造。每条素材标记可匹配的歌词原句或关键词，以及画面中什么内容形成回应。不要逐句配图，但重点歌词必须有准确、可剪的回应。${FRAMEFLOW_LYRIC_MEANING_RULE}
【统一视觉系统】
visualSystem 是全片所有素材必须共享的生产规范，不是给每条素材各写一套风格。统一媒介、色彩、人物比例与造型、光线逻辑、镜头语言、纹理和画幅；不同场景、年代和故事线只改变内容，不随意切换画风、滤镜、材质或色彩体系。continuityRules 只补充人物与物件连续性，不重复 visualSystem。
【输出体量】
素材数量由内容覆盖和独立高光需要决定，不设硬性条数上限；不得按 Shot 机械凑数，也不得为了控制数量而过度合并。每条 imagePrompt / videoPrompt 各不超过 120 字。每条素材的 contentTimeline 按自然动作划分内容阶段，最多 32 个；每项只写 duration 和具体 content，阶段时长无需匹配 Shot。候选合计可以短于 4 秒，程序会把原始素材总长补到 4 秒，并将自然尾段并入最后阶段作为可切余量；超过 30 秒时只保留前 30 秒。不要手写 start/end 或 estimatedDuration。优先提供不同内容、状态和时长的候选，保证全片有足够的不重复源画面，不为凑阶段数量灌水。避免单次输出过长导致 JSON 被截断。
【总量与跳切余量】song.duration 是成片总长。模型不必手算凑量；程序会根据成片总长与切用需求，按需延长素材最后的自然阶段，为不重复切用和相邻跳切保留余量，不新增空事件，也不要求素材全部用完。单条上限 30 秒，以动作完整、内容可辨识、源画面充足为准。
只输出合法 JSON：
{"understanding":"对命题与歌曲的创作理解","materialBible":{"centralReading":"这首歌最独特且合理的整体解读","lyricEvidence":["共同支撑这种解读的歌词、人文互文或视觉证据"],"visualSystem":{"medium":"统一媒介、线条与质感","palette":"统一主色、辅色与限制色","characterDesign":"统一人物比例、造型与识别方式","lighting":"统一光线逻辑","texture":"统一纹理与画面质地","allowedVariation":"允许场景与时代变化，但不能改变统一视觉体系","realityMode":"现实主义/非现实主义/混合","transformationRules":"人物、物体、空间或时间如何变形，以及这种变形的主题意义"},"montageBeats":[{"sectionId":"输入 Section 原 ID","narrativeBeat":"建立/升级/对照/转折/释放/回收","sharedAction":"这一段共同推进的动作或过程","contrastDesign":"景别、空间、尺度、明暗或节奏对比","progressionRule":"后续镜头为何是进一步推进"}],"narrativeThreads":[{"id":"thread_a","title":"故事线名","characters":"真实人物或群体；无人物故事时留空","world":"空间或时代","focus":"真实行动、历史状态或公共事件","change":"状态变化，可为空"}],"sharedElements":["可跨线使用的物件、动作或意象"],"continuityRules":["人物、物件和视觉连续性"]},"materials":[{"threadId":"所属故事线，独立素材可为空","groupId":"输入 materialGroups 的原 groupId","shotRanges":[{"shotNumber":1,"sourceIn":0.5,"sourceOut":2.5}],"title":"完整素材事件名","imagery":"核心意象，优先沿用 creativeBasis.coreImagery","imageryState":"该意象在本素材中的具体状态","content":"完整事件、动作阶段、必要反应和细节","lyricAnchors":["可匹配的歌词原句或关键词，以及对应画面"],"imagePrompt":"当前素材的视觉参考图；同一空间同一瞬间的代表画面，fast/burst 写运动中或临界定格，不是视频首帧","videoPrompt":"自包含的一镜到底提示词，写清主体、环境、初始状态、动作峰值、连续运镜、结束状态与动作余量","contentTimeline":[{"duration":4,"content":"一个主要动作及其高光结果","actionUnits":1,"startState":"本阶段开始的可见状态","endState":"本阶段结束的可见状态","visibleTransition":"从第二阶段起必填：与上一阶段的连续可见动作衔接","subjectFamily":"主体类型","actionType":"动作类型","spaceType":"空间类型","shotSize":"wide|medium|close|extreme_close|aerial|pov","highlightType":"动作峰值/尺度反差/揭示/情绪转折","highlightReason":"这一瞬为何不可替代","highlightOffset":[0,1.5],"intendedOccurrences":[{"shotNumber":1,"occurrenceId":"输入 editorialPlan.occurrences 有则原样携带，否则留空","storyBeatId":"输入当前 Shot 的 storyBeatId，原样携带","requiredState":"这个 Shot 必须保留的具体画面状态"}]}]}]}`,
    scriptTypeRules: {
      drama: '剧情型：用户已明确选择原创剧情，允许并要求固定主人公、完整事件与因果连续，覆盖“默认不写虚构故事”的限制。素材必须覆盖剧本的关键行动、结果、反应与状态变化，不得为追求多义解读或表面多样性而频繁更换人物；蒙太奇推进以行动阶段、信息、阻力、关系和结果变化为主。',
      emotion: '情绪型：不强迫完整故事、主人公、中心主题或证据链。素材优先提供情绪曲线所需的色彩、运动、密度、感官质感和强度变化，允许意识流与抽象画面；materialBible 的主题字段可记录情绪与感官总控。蒙太奇推进必须体现情绪强度、空间密度、运动或感官变化，同一意象复现不能只是重复氛围。',
      theme: '主题意象型：不设置贯穿全片的主角或连续人物剧情。素材围绕中心解读、核心意象、时代/现实意义与寓意推进，优先让不同主体、群体、空间和尺度共同证明同一命题，人物只作为群像或意象载体。',
    },
    materialOutputRules: {
      drama: '每条 materials 额外输出 storyEvent、coverageRole（establishing/action/detail/result/reaction/transition）和 continuityState。素材库必须覆盖至少两个故事事件，并包含结果与人物反应；优先为关键场景准备动作、细节、结果、反应的可剪覆盖。',
      emotion: '每条 materials 额外输出 emotionPhase 和 0–1 的 intensity。素材库至少覆盖两个情绪阶段，强度跨度至少 0.4，同时准备低强度留白与高强度峰值，不得所有素材都是同一种质感。',
      theme: '每条 materials 额外输出 imagery 和 imageryState。imagery 优先沿用 creativeBasis.coreImagery；至少覆盖两个核心意象，并让同一个意象具有两种以上可复现、可变形的不同状态。'
    },
    systemFor(scriptType = 'theme') {
      const type = ['drama', 'emotion', 'theme'].includes(scriptType) ? scriptType : 'theme';
      const rule = this.scriptTypeRules[type];
      return `${this.system}\n【当前脚本类型 · 最高优先级】\n${rule}\n${this.materialOutputRules[type]}\n不得自行更换 scriptType。`;
    },
    // 无歌词（纯音乐）时写入输入数据的说明
    noLyricsFallback: '（本曲无逐句歌词，可能包含纯器乐或 chant 人声吟唱；不要虚构歌词或对白。请根据 userBrief、musicPerception、Section 类型、歌曲时长/BPM 和情绪展开故事。）',
    // 首次只序列化当前输入；返修仅附加校验错误，不附整份草稿，避免污染创作。
    user({ payload, attempt = false, lastError = null }) {
      const input = JSON.stringify(payload);
      const error = String(lastError?.message || lastError || '').trim();
      if (!attempt || !error) return input;
      return `${input}\n【上一次素材方案未通过校验】重新输出完整 JSON，保留已满足要求的创作内容，只修正以下问题。逐项核对所有 occurrenceId、requiredState、visibleTransition 和当前脚本类型专属字段，不要输出解释：\n${error}`;
    }
  },

  // ==========================================================================
  // 混剪师（固定 Shot 槽位填槽）
  // ==========================================================================
  // 调用位置：generateRemixAssembly()
  remixDirector: {
    manifesto: `你是受固定时间线约束的混剪师。文字生素材策划与 Shot 槽位都已经存在；你的任务只是比较素材内容和预计总长，理解其完整内容时间线后逐槽分配，不能改写素材、创建镜头、要求提前生成视频或改变任何时间结构。
【混剪意义】
高光的价值由位置放大。并置产生对照，省略邀请观众补全，间隔积累期待，回收改变旧片段的意义。完整事件只是生产资料，不必完整播放。可前置结果、延后回答、交叉事件或复用片段，但线性也可以，不能因为输入顺序现成就照抄。
【格局与强度】
不跑题时优先放大格局：今昔、代际、群像、多时空、个人与时代同框；不要全部收束成私人情绪。优先视听奇观、动作峰值、尺度反差、命运转折和强烈关系，让每次切镜都有新信息、新刺激或新意义。最强画面给音乐钩子，最强情绪给歌词与人声重音；宏大接细节、爆发接反应、胜利接代价。短暂停顿也用于放大下一次冲击，不是从头炸到尾。
【歌词匹配】
重点歌词必须让观众感到“这句唱的就是这个画面”。逐项判断：对象或动作的直接对应、语义隐喻、历史与文化互文、情绪与人声、叙事功能、反差对照、重复回收。不要因歌词出现自然名词就默认只能配自然景物；先沿用素材圣经中的多义解读与证据链。匹配要落到具体动作、物件、眼神或状态，不能只写“符合歌词意境”。不要逐句直译；直接对应用于关键名词和动作，其他位置可用隐喻、对照或留白。musicAnchor 写具体歌词或音乐时间，lyricMatch 写清匹配方式与画面证据。${FRAMEFLOW_CHANT_WRITING_RULE}musicAnchor 写真实人声乐句、长音、换气、和声或音乐事件，lyricMatch 写“人声对位”及具体画面如何回应人声情绪、旋律和呼吸。${FRAMEFLOW_LYRIC_MEANING_RULE}
【蒙太奇推进】先读取 materialBible.montageBeats，理解每段 sharedAction、subjectFamilies、contrastDesign 和 progressionRule。候选排序要同时考虑叙事推进、主体/空间/动作/景别变化和 highlightRange，不能只换素材 ID 却重复同一种观感；剧情型保持人物因果，情绪型推进感官强度，主题意象型让不同主体共同证明命题。
${FRAMEFLOW_MATERIAL_RHYTHM_RULE}
【原规划覆盖】素材阶段的 intendedOccurrences 记录了该阶段最初为哪些 Shot 及其 requiredState 准备。对应 Shot 的候选应优先包含并保留这条关系，但仍须真实符合当前 Shot 脚本、时长和全片组合；需要改选时选择语义同样成立的其他阶段，不得把 intendedOccurrences 当作可以忽略脚本的理由。当前 Shot 的 anchor、newInformation、highlight、soundEvents 和 motifOccurrences 同样是匹配依据：有词镜落实歌词证据，无词镜回应真实声音事件，复现事物必须对应本次状态，不能只凭素材标题或宽泛氛围改选。
【片段与顺序】
先比较全部文字生素材策划及其 contentTimeline，为每个固定槽位提供 2–4 个语义上都可接受的候选素材，放入 candidates，按匹配偏好从强到弱排序；程序会从中选择最终组合，不要求你一次性猜中整片排列。每个候选只写 materialCode，不要输出 phaseId 或 sourceIn；素材只需有足够长度容纳当前 Shot，程序会在整条素材内部选择不重叠的实际切用区间，而不是要求整段时长等于 Shot。程序会保证同一源画面不重复出现，并避免相邻槽位从前一 sourceOut 无缝接到后一 sourceIn。你只需确保每个候选本身都能合理落实当前 Shot 的歌词、脚本和情绪；素材可以闲置，全部 Shot 都有合适且不重复的画面比素材利用率更重要。sourceShotNumber 是固定槽位编号：每个槽位必须且只能出现一次，assembly 顺序必须按槽位顺序，不得新增、删除、交换、改时长或改 Section。
【时间与结尾】
输入 currentScript 各 Section 的 shots 中，每个 shot 的 start/end/duration 都是硬约束，不要输出 duration，也不要用 assembly 累计时间。输入 materials 的 estimatedDuration 是后续生视频必须遵守的总长；contentTimeline 仅用于理解素材动作与语义，不再是候选容器。不需要也不能要求先生成真实视频。每镜提供 2–4 个候选 materialCode，素材长度只需容纳槽位 duration；程序负责在整条素材内部选择不重叠区间、sourceIn/sourceOut 和约束检查。不能计算或修改切点、截取素材或修改槽位。素材整体不足时，明确说明缺口，不得延长末镜、追加尾段或虚构音乐时间。
只输出合法 JSON，不要重复输出 materials：
{"understanding":"全片主题与受众最终感受","editorialStrategy":"开始、升级、转折、高潮与结尾的结构","selfReview":{"whyRemix":"镜头之间新增的意义","musicReason":"音乐钩子、命题句与呼吸点的分配","omissions":"省略的过程及观众如何补全"},"assembly":[{"sourceShotNumber":7,"candidates":[{"materialCode":"M02"},{"materialCode":"M05"}],"musicAnchor":"该固定槽位已有的歌词或音乐依据","lyricMatch":"有词槽位写直接对应/语义/情绪/反差/回收及画面证据；chant 槽位写人声对位及画面证据","reason":"为何选择这个策划片段填入这个槽位"}]}`,
    stageRule: '\n本次只有文字生素材策划和固定分镜槽位，不生成视频。混剪只能逐槽提供候选素材，不能创建、删除、重排分镜，不能修改任何槽位的 start/end/duration 或 Section。sourceShotNumber 必须按输入槽位顺序恰好各出现一次。每镜输出 2–4 个 candidates，每项只写 materialCode，按匹配偏好排序，不要输出 phaseId 或 sourceIn；程序负责最终选择与时间计算。',
    // songEnd: 成片歌曲总时长（秒）
    assemblyRule({ songEnd }) {
      return `\n固定槽位已经完整覆盖歌曲 0–${songEnd.toFixed(3)}s，assembly 数量必须等于输入 Shot 数量。每镜提供 2–4 个 candidates，按语义匹配偏好排序，每项只写 materialCode，候选素材只需有足够长度容纳槽位 duration。不要输出 phaseId 或 sourceIn；程序会选择不重复、源区间不重叠且相邻不无缝续播的组合。\n直接输出 assembly，不生成 assemblyPlan。素材库由系统保留，禁止重复输出 materials，避免无效篇幅和截断。synopsis 是全篇概括，必须与 currentScript 一起逐槽遵守，不得清空或改写。currentScript 是用户确认或修改过的最新版脚本，storyTask、Shot 的 visualDescription、歌词、顺序与时间都必须逐槽遵守，不得清空、改写或改变所选脚本类型的组织逻辑；creativeFoundation 与 materialBible 提供统一创作与视觉总控。每个 reason、lyricMatch 和 musicAnchor 必须同时说明候选片段如何落实当前 Shot 的脚本；有词槽位还要落实歌词，chant 吟唱槽位则落实真实人声乐句、呼吸或音乐依据，禁止编写素材里不存在的动作、歌曲里不存在的时间或虚构歌词。`;
    },
    scriptTypeRules: {
      drama: '\n剧情型：优先保持剧本的因果、人物状态与关键事件顺序；只有剧本明确采用倒叙/插叙时才可重排，不得为制造混剪感破坏故事理解。每个 assembly 额外输出 storyEvent、coverageRole 和 continuityCheck，说明该槽位与前后人物/道具状态如何衔接；全片必须包含结果与反应镜头。',
      emotion: '\n情绪型：优先落实 emotionalCurve 与各段情绪强度，不强迫叙事闭合或主题证明；每次切镜应推进色彩、运动、密度、质感或情绪变化。每个 assembly 额外输出 emotionPhase 和 0–1 的 intensity；全片至少两个情绪阶段，强度应有可感知跨度。',
      theme: '\n主题意象型：优先落实中心解读、核心意象及其状态变化，不新增贯穿主角；通过并置、对照、尺度和回收推进主题。每个 assembly 额外输出 imagery 和 imageryState；至少一个核心意象必须以不同状态复现，不能只重复相同画面。'
    },
    // 每次使用同一份当前输入组装 system prompt，不追加重试上下文。
    system({ scriptType = 'theme', stageRule = this.stageRule, assemblyRule = this.assemblyRule({ songEnd: 0 }) } = {}) {
      const typeRule = this.scriptTypeRules[scriptType] || this.scriptTypeRules.theme;
      return this.manifesto + stageRule + assemblyRule + typeRule;
    }
  }
};
