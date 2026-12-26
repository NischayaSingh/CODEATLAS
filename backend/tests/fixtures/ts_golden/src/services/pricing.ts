const RATES = { gold: goldRate, plain: () => 1 };
const FREE_SHIPPING = 100;

function goldRate() {
  return 0.8;
}

export class Pricing {
  total(lines: string[], tier: keyof typeof RATES = "plain") {
    const sum = lines.length * 10 * RATES[tier]();
    return sum > FREE_SHIPPING ? sum : sum + 5;
  }
}
