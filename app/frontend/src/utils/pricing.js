/**
 * Shared pricing utilities for KGS.
 * Ensures consistent MRP calculation across the app.
 */

/**
 * Returns the real database MRP when strictly greater than selling price.
 * Never fabricates synthetic MRP markups.
 * @param {number} price
 * @param {number} _id
 * @param {number} dbMrp
 * @returns {number}
 */
export function getMRP(price, _id = 1, dbMrp = 0) {
  const numPrice = Number(price) || 0;
  if (dbMrp !== undefined && dbMrp !== null) {
    const numMrp = parseFloat(dbMrp);
    if (Number.isFinite(numMrp) && numMrp > numPrice) {
      return numMrp;
    }
  }
  return numPrice;
}

/**
 * Calculates saving percentage.
 * @param {number} price
 * @param {number} mrp
 * @returns {number}
 */
export function getDiscount(price, mrp) {
  if (!mrp || mrp <= price) return 0;
  return Math.round(((mrp - price) / mrp) * 100);
}
