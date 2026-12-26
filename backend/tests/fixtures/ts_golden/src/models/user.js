const mongoose = require("mongoose");
const schema = new mongoose.Schema({ email: String });
const User = mongoose.model("User", schema);
module.exports = { User };
