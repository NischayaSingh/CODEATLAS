export function logger(req, res, next) {
  console.log(req.url);
  next();
}
export const format = (x: string) => x.trim();
