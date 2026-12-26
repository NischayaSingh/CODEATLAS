// SPDX-License-Identifier: MIT
pragma solidity ^0.8.20;

import {IToken} from "./core/IToken.sol";

contract Token is IToken {
    mapping(address => uint256) public balances;
    uint256 public constant CAP = 1_000;

    function move(address from, address to, uint256 amount) external returns (bool) {
        require(balances[from] >= amount, "Balance too low");
        balances[from] -= amount;
        balances[to] += amount;
        return true;
    }
}
