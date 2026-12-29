"use client";

import Link from "next/link";
import { useRef, useState } from "react";
import { CircleHelp, X, ArrowRight } from "lucide-react";

// Each destination is an independent entry point, never a detail page without its ID.
const guides: Record<string, [string, string, string, string, string]> = {
  home: ["今天从哪里开始？","有复习任务时，先点最上方的推荐。第一次来，可以填入例题看看怎么提问。","还没配置在线讲解？先做一个可以动手操作的实验。","试试离线实验","offline"],
  badges: ["怎么看自己的进步？","先看看已获得的徽章，再读一枚想获得的徽章下面的说明。","每天做一点就好。没点亮的徽章不会扣分。","回到今日学习",""],
  books: ["把错题做成一本书","先选学科，再点「生成复习书」。想一起练相似题，就勾选变式。","还没有错题时，先去错题本手动加一道。","去错题本","mistakes"],
  "books/*": ["读完一节，试着自己做","从目录选一节，先想想当时为什么做错，再看解析。","做完随堂小测，点「检查答案」。想下次再看，可以收藏本页。","回到复习书列表","books"],
  boost: ["找出卡住的那一步","对照最近的错题，看错误出在读题、计算还是方法。","有到期题就做专项训练。没有到期题，可以回错题本再看一遍原题。","查看错题本","mistakes"],
  calendar: ["给复习找个时间","选一天查看安排，点「今天」回到当天。","想增加一项复习？新建笔记时选好复习日再保存。","打开笔记与复习","notebook"],
  canvas: ["在原卷上找题","打开目录，点题目定位。拖动画面可以移动，滚轮可以放大。","先核对题目范围，漏掉的题可用「补题」加上。","换一份试卷","papers"],
  "canvas/print": ["打印前检查两件事","先核对页数和题目，再看看原来的手写答案有没有保留。","「按题型重排」使用识别出的题目，图形和公式要对照原卷检查。","回试卷库","papers"],
  capture: ["拍清一整页试卷","把纸放平，遮住姓名和学号，拍全四角。也可以直接导入文件。","识别后核对题号和题干。只想问一道题，可以直接进入讲题页。","问一道题","chat"],
  chat: ["怎样问更容易听懂？","写出题目和卡住的地方，比如「36 加 27，个位满十怎么办？」","想自己先试就选提示模式。需要看完整步骤就选完整讲解。发送前请遮住个人信息。","找以前问过的题","history"],
  "chat/*": ["接着上次的思路问","先看上一条讲解，指出具体哪一步没懂，再继续问。","看到「未发送」时，先复制问题，再按页面提示处理。","查看历史对话","history"],
  courseware: ["把一道题变成微课","选错题或输入题目，先预览，核对题目再决定是否生成。","生成需要在线模型，可能消耗额度。没有配置时可以先做离线实验。","去离线实验室","offline"],
  "courseware/player": ["跟着课件学习","看完一步先停一下，自己想想下一步，再继续。","打开失败时，从课件列表重新选择一课。","返回题目课件","courseware"],
  experiments: ["先猜一猜，再动手","选一个实验，先看它要解决什么问题。","每次只改一个条件，观察读数和现象有什么变化。","查看离线实验","offline"],
  "experiments/*": ["把实验做两遍","第一次记下原来的结果，第二次只改一个条件。","比较两次结果，试着说说为什么会不同。","换个实验","experiments"],
  history: ["找回以前问过的题","搜索题目里的一两个词，或按日期找那次对话。","点开对话可以继续问。还没有记录时，先去输入一道题。","开始提问","chat"],
  knowledge: ["教材准备好了吗？","看书名旁的提示。暂时不能查找时，仍能从资料架看原文件。","请家长点管理按钮，检查教材和设置。","去选书","materials"],
  "knowledge-lessons": ["找一节可以播放的微课","按学科、年级或知识点搜索。「待生成」表示还不能播放。","没有结果时取消「只看有课」，也可以先读知识卡。","打开知识地图","knowledge-map"],
  "knowledge-map": ["从哪张卡开始？","点学科，选课本，再点章节和卡片。","收藏后，下次可以从目录上方直接打开。","去今日学习",""],
  "kp/*": ["先看，再说一遍","看核心概念。有自测时，先把答案说给自己听，再点口头回答。","想下次接着看，就收藏这张卡。","回知识卡目录","knowledge-map"],
  "material-links": ["对照原文找错因","先选一份教材或试卷，再选知识点，对照原文和做错的题。","待确认的片段请先核对。没有记录时，先从资料架添加文件。","打开资料架","materials"],
  materials: ["读资料，还是用它讲题？","添加文件后，想自己看就点「看原文件」，想留下问题就点「写笔记」。","要让讲题引用文件，先收进教材库，等它变为可检索。","检查教材库进度","knowledge"],
  mistakes: ["从一道错题开始","点「手动加错题」，输入题目。有标准答案时一起填上，方便练习时核对。","到期的题在今日训练里复习。想做纸质练习，可以按学科筛选后组练习卷。","去今日训练","training"],
  notebook: ["写下今天新懂的一件事","点「新建笔记」，用自己的话写下思路，或留一个下次要回答的问题。","选复习日并保存。到那天先试着回忆，再看笔记。","查看学习日历","calendar"],
  offline: ["不联网也能做实验","先选一个实验，试着拖动滑块，观察两边的变化。","准备断网时，先展开「管理离线包」检查缓存。","回到今日学习",""],
  paper: ["从一张卷子里选题","先核对题号和题干。公式不完整时，点「看原卷」对照。","把需要再做的题收进错题本，之后可以按知识点复习。","查看错题本","mistakes"],
  papers: ["找到上次的试卷","看整页选「看原卷」，只找一道题选「题目列表」。","给试卷改个容易记的名字，例如「周三数学小测」。","拍整页或导入","capture"],
  parent: ["第一次陪孩子使用","先核对孩子的名字和学段。家里有多个孩子，请分别新建档案。","打开周报，和孩子选一道最近的错题，听听孩子是怎么想的。","查看本周报告","report"],
  report: ["怎样读这份报告？","先看时间范围，再看孩子复习了哪些题。不同练习的统计口径可能不同。","可以问孩子「哪一步想再试一次？」一起定一个小目标。","返回家长空间","parent"],
  plan: ["把薄弱点变成小目标","从最近的错题生成计划。一次只挑一个目标，先练或请老师讲。","想过几天再试，就在目标旁记笔记并安排复习。","查看复习安排","calendar"],
  practice: ["怎样开始第一次练习？","有错题就点「从错题本导入」，没有错题可手动加题。原题会保留。","答完先看解析，再练下一道。没有标准答案的题不判分。","查看错题本","mistakes"],
  reading: ["从一本读物开始","从资料架点「打开阅读」，或在这里选一本书接着读。","读到想再看的地方，可以加书签或写批注。","回到资料架","materials"],
  "reading/*": ["读到哪里了？","点加书签记下位置。点「没看懂」记下难点。","从批注里点页码，就能回到原文。","回阅读中心","reading"],
  settings: ["家长先看这里","本机练习和笔记可以先用。在线讲解需要家长配置模型，使用时可能消耗额度。","配置后打开「能力状态」检查。拍题前请遮住姓名、学校和学号。","查看配置教程","settings/help"],
  "settings/help": ["配置前先确认","请家长核对服务商、费用和使用范围，再决定是否开通。","不要把密钥发到聊天里。完成后回设置应用配置，再看能力状态。","返回设置","settings"],
  training: ["今天先复习哪道题？","先独立作答，再对照答案，用自己的话复述做法。","没有到期题时不用重复刷题。想回顾某一道，可以在错题本里找。","查看错题本","mistakes"],
  worksheet: ["先做题，再核对","先检查范围和题量。要留出更多书写位置，选「解答题多留答题空间」。","打印练习卷后再单独打印答案页，避免提前看到答案。","回错题本选题","mistakes"],
  writing: ["写完记得保存","新建文档，起一个好找的标题。写完一段就点保存，看到「已保存」再换文档。","在线批改需要配置模型。没有配置也可以写作、保存和重新打开。","回到今日学习",""],
};

export function PageGuide({path}: {path:string}) {
  const [show, setShow] = useState(false);
  const ref = useRef<HTMLDialogElement>(null);
  const key = path.replace(/^\/tutor\/?/, "") || "home";
  const item = guides[key] ?? guides[key.split("/")[0] + "/*"];
  if (!item) return null;
  const [title, first, second, label, route] = item;
  return <>
    <button type="button" className="lk-guide-open" aria-haspopup="dialog" aria-label="这页怎么用" title="这页怎么用" onClick={()=>{setShow(true);ref.current?.showModal()}}>
      <CircleHelp size={17}/><span>怎么用</span>
    </button>
    <dialog className="lk-guide" ref={ref} aria-labelledby="lk-guide-title" onClose={()=>setShow(false)} onClick={e=>{if(e.target===e.currentTarget)ref.current?.close()}}>
      {show && <section>
        <h2 id="lk-guide-title">{title}</h2>
        <ol><li>{first}</li><li>{second}</li></ol>
        <div>
          <Link className="lt-link" href={route ? "/tutor/"+route : "/tutor"} onClick={()=>ref.current?.close()}>{label}<ArrowRight size={15}/></Link>
          <button className="lt-btn lt-btn-primary" type="button" onClick={()=>ref.current?.close()}>知道了</button>
        </div>
        <button type="button" className="lk-guide-close" aria-label="关闭使用说明" onClick={()=>ref.current?.close()}><X size={18}/></button>
      </section>}
    </dialog>
  </>;
}
