// 앱 틀이 화면과 공용 컴포넌트에 나눠 주는 것: ShellContext(ctx), 휴대폰 폭 여부, 하단 내비 바꾸기
import { createContext, useContext, useEffect, useSyncExternalStore } from "react";

/** 휴대폰 배치 기준 폭. 이 폭 미만이면 휴대폰 틀(48px 머리줄 + 하단 탭 4칸) */
export const PHONE_MAX = 899;
const PHONE_QUERY = `(max-width: ${PHONE_MAX}px)`;

/** App이 넣는 ctx (화면이 받는 props와 같은 객체). 학회 밖(로그인·내 학회 목록)에서는 null */
export const ShellContext = createContext(null);

/** 공용 컴포넌트(StarButton, RoomBadge, Marks …)가 ctx를 꺼내 쓴다. 화면은 props로 받은 ctx를 써도 된다 */
export function useShell() {
  return useContext(ShellContext);
}

function subscribe(cb) {
  const mq = window.matchMedia(PHONE_QUERY);
  mq.addEventListener("change", cb);
  return () => mq.removeEventListener("change", cb);
}
const snapshot = () => window.matchMedia(PHONE_QUERY).matches;

/** 휴대폰 폭(< 900px)이면 true. 창 크기가 바뀌면 다시 그린다 */
export function useIsPhone() {
  return useSyncExternalStore(subscribe, snapshot, () => false);
}

/** 하단 내비 자리를 바꾸는 통로 (D16: 담기 트레이). App이 값을 넣는다 */
export const BottomBarContext = createContext(() => {});

/**
 * 휴대폰 하단 탭 자리에 node를 대신 보여 준다 (예: 발표 상세의 담기 트레이, D16).
 * node가 null이면 하단 탭으로 돌아간다. 화면을 떠나면 자동으로 되돌린다.
 * 데스크톱에서는 아무것도 하지 않는다 (트레이는 화면 안에 직접 그린다).
 * deps: node를 다시 만들어야 하는 값들 (useEffect 의존성과 같음)
 */
export function useBottomBar(node, deps = []) {
  const set = useContext(BottomBarContext);
  useEffect(() => {
    set(node || null);
  }, deps); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => () => set(null), [set]);
}
