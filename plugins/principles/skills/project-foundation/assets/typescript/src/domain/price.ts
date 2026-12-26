export function total(
	cents: readonly number[],
	discountPercent: number,
): number {
	if (discountPercent < 0 || discountPercent > 100) {
		throw new RangeError(`discount must be 0 to 100, not ${discountPercent}`);
	}
	const sum = cents.reduce((a, b) => a + b, 0);
	return Math.floor((sum * (100 - discountPercent)) / 100);
}
