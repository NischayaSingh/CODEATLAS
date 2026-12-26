// SPDX-License-Identifier: MIT
pragma solidity ^0.8.20;

import {Token} from "../src/Token.sol";
import {Vault} from "../src/Vault.sol";

contract Deploy {
    function run() external {
        Token token = new Token();
        new Vault(token);
    }
}
