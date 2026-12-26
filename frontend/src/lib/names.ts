/** File names that say little without the folder they are in. */
const COMMON =
  /^(index|page|layout|route|loading|error|template|__init__|__main__|main|models|views|urls|admin|apps|forms|utils|types)\.\w+$/;

/** A file's name, with its folder when many files are called the same. */
export function fileName(path = "") {
  const parts = path.split("/");
  const name = parts.pop() ?? "";
  const folder = parts.pop();
  return folder && COMMON.test(name) ? folder + "/" + name : name;
}
