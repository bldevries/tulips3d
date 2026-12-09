/** Max of a plain array or typed array, without `Math.max(...arr)` -
 * that spreads every element into its own function argument, which
 * throws RangeError: Maximum call stack size exceeded once the array
 * gets long enough (confirmed empirically: works at 100,000 elements,
 * throws at 131,072, on this engine - the exact cliff is an engine
 * implementation detail, not something to rely on). Used on time-series
 * arrays (omega_surf, derived omega_orb) whose length is the dataset's
 * own t_resolution - today's example runs are nowhere near that size,
 * but a MESA run resampled at a much finer time resolution plausibly
 * could be, so this scales to any length with no call-stack cost at
 * all. Empty array returns -Infinity, matching Math.max()'s own
 * convention. */
export function arrayMax(arr) {
  let max = -Infinity;
  for (let i = 0; i < arr.length; i++) {
    if (arr[i] > max) max = arr[i];
  }
  return max;
}
