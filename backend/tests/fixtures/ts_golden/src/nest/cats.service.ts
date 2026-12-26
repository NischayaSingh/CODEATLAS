import { Injectable } from "@nestjs/common";
import { InjectRepository } from "@nestjs/typeorm";
import { Repository } from "typeorm";
import { Cat } from "./cat.entity";

@Injectable()
export class CatsService {
  constructor(@InjectRepository(Cat) private repo: Repository<Cat>) {}

  findAll(): Promise<Cat[]> {
    return this.repo.find();
  }

  async feed(id: string) {
    const cat = await this.repo.findOneBy({ id });
    cat.fed = true;
    await this.repo.save(cat);
  }
}
