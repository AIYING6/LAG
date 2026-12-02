import type { Missile } from '@/types/battlefield';

export function isRenderableMissile(missile: Missile | null | undefined): boolean {
  if (!missile?.position) return false;
  const status = missile.status;
  // hit/miss/destroyed: 爆炸后不再渲染导弹本体（轨迹/标记一并清除）
  return status !== 'destroyed' && status !== 'hit' && status !== 'miss';
}
