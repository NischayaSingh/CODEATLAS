const express = require("express");
const { User } = require("../models/user");
const mail = require("../mail");
const router = express.Router();

router.post("/", async (req, res) => {
  const user = await User.create(req.body);
  mail.welcome(user);
  res.json(user);
});

router.get("/:id", async (req, res) => {
  res.json(await User.findById(req.params.id));
});

module.exports = router;
