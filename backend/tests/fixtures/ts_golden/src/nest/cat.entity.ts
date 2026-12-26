import { Entity, Column } from "typeorm";

@Entity("cats")
export class Cat {
  @Column()
  fed: boolean;
}
