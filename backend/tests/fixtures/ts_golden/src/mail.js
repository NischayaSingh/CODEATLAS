const axios = require("axios");

exports.welcome = async function (user) {
  await axios.post("https://api.mailgun.net/v3/send", { to: user.email });
};

module.exports.goodbye = function (user) {};
