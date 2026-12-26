// SPDX-License-Identifier: MIT
pragma solidity ^0.8.20;

import {Token} from "../src/Token.sol";
import {Vault} from "../src/Vault.sol";

contract VaultTest {
    Vault vault;

    function setUp() public {
        vault = new Vault(new Token());
    }

    function test_deposit() public {
        vault.deposit(5);
    }
}
