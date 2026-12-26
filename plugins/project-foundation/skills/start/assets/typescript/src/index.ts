import { readCents } from "./adapters/files.ts";
import { total } from "./domain/price.ts";

const [path = "", discount = "0"] = process.argv.slice(2);
console.log(total(readCents(path), Number(discount)));
