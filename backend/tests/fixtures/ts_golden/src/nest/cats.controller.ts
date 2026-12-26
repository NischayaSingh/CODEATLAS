import { Controller, Get, Post, Body, Param } from "@nestjs/common";
import { CatsService } from "./cats.service";

@Controller("cats")
export class CatsController {
  constructor(private readonly cats: CatsService) {}

  @Get()
  findAll() {
    return this.cats.findAll();
  }

  @Post(":id/feed")
  feed(@Param("id") id: string) {
    return this.cats.feed(id);
  }
}
