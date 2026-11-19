// 공용 UI 묶음. 화면은 여기서만 가져다 쓴다: import { StarButton, TalkMarks, … } from "./ui/index.js";
export { Ico, icon, ICON_NAMES } from "./icons.jsx";
export { ShellContext, BottomBarContext, useShell, useIsPhone, useBottomBar, PHONE_MAX } from "./shell.js";
export { Mark, RealBadge, REAL_TEXT, RoomTrack, FictionTag, Chip, NowChip, RecMark, TalkMarks, SendLine } from "./marks.jsx";
export { StarButton } from "./StarButton.jsx";
export { RoomBadge, LocationSheet } from "./location.jsx";
export { Sheet } from "./Sheet.jsx";
export { dismissRecommendation, dropDismissals, flushDismissals, useHiddenRecs } from "./recs.js";
export {
  AI_REASON, aiReason, availability, isReal, speakerLabel, roomLabel, roomCode, placeFloor, placeLabel,
  findConflicts, conflictGroups, talkAria,
} from "./talk.js";
export { parseHash, routeOf, qs, hrefOf, setQuery, useHash, useHashQuery, TALK_TABS } from "./route.js";
