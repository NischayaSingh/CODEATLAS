// SPDX-License-Identifier: MIT
pragma solidity ^0.8.20;

import "@openzeppelin/contracts/access/Ownable.sol";
import {Base} from "@core/Base.sol";
import {IToken} from "@core/IToken.sol";
import {Fees} from "./libraries/Fees.sol";

contract Vault is Base, Ownable {
    using Fees for uint256;

    struct Deposit {
        uint256 amount;
        bool open;
    }

    IToken public token;
    mapping(address => Deposit) public deposits;
    uint256 private total;

    event Deposited(address who, uint256 amount);

    constructor(IToken _token) Ownable(msg.sender) {
        token = _token;
        keeper = msg.sender;
    }

    function deposit(uint256 amount) external {
        require(_open(), "Vault is closed");
        require(amount > 0, "Nothing to deposit");
        uint256 fee = amount.cut();
        token.move(msg.sender, address(this), amount);
        deposits[msg.sender] = Deposit(amount - fee, true);
        total += amount - fee;
        emit Deposited(msg.sender, amount);
    }

    function withdraw() external {
        Deposit storage mine = deposits[msg.sender];
        require(mine.open, "Nothing here");
        _pay(msg.sender, mine.amount);
        delete deposits[msg.sender];
    }

    function sweep() external onlyOwner {
        _pay(owner(), total);
    }

    function _pay(address to, uint256 amount) private {
        total -= amount;
        try token.move(address(this), to, amount) returns (bool ok) {
            require(ok, "Token refused");
        } catch {
            revert("Token failed");
        }
    }
}
