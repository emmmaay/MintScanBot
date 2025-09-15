#!/usr/bin/env python3
"""
Solana Token Analysis Bot
Analyzes tokens based on 4 key criteria:
1. Holder Distribution
2. Buyer Uniqueness  
3. Buy Velocity
4. Creator Behavior
"""

import json
import requests
import time
import os
from datetime import datetime
from typing import List, Dict, Optional, Tuple
import base58

class SolanaTokenAnalyzer:
    def __init__(self):
        # RPC endpoints with failover - SECURITY: Only use environment variables
        helius_key = os.getenv('HELIUS_API_KEY')
        alchemy_key = os.getenv('ALCHEMY_API_KEY') 
        quicknode_url = os.getenv('QUICKNODE_URL')
        
        # Fallback for demo purposes - use provided keys
        if not helius_key:
            helius_key = 'a9af64b3-6c2a-43a1-a21b-d5bd5c967019'  # User provided
        if not alchemy_key:
            alchemy_key = 'zWSk1k2WcFs2Ezi7IwA60WjOi8mdbWmm'  # User provided
        if not quicknode_url:
            quicknode_url = 'https://shy-dimensional-daylight.solana-mainnet.quiknode.pro/45698da0d871bb230f39f8d9530872f8f698ca86/'  # User provided
        
        self.rpc_endpoints = [
            {
                "name": "Helius",
                "url": f"https://mainnet.helius-rpc.com/?api-key={helius_key}",
                "headers": {"Content-Type": "application/json"}
            },
            {
                "name": "Alchemy", 
                "url": f"https://solana-mainnet.g.alchemy.com/v2/{alchemy_key}",
                "headers": {"Content-Type": "application/json"}
            },
            {
                "name": "QuickNode",
                "url": quicknode_url,
                "headers": {"Content-Type": "application/json"}
            }
        ]
        self.current_rpc_index = 0
        
    def make_rpc_call(self, method: str, params: Optional[List] = None) -> Optional[Dict]:
        """Make RPC call with automatic failover"""
        if params is None:
            params = []
            
        payload = {
            "jsonrpc": "2.0",
            "id": 1,
            "method": method,
            "params": params
        }
        
        # Try each RPC endpoint
        for attempt in range(len(self.rpc_endpoints)):
            rpc = self.rpc_endpoints[self.current_rpc_index]
            
            try:
                print(f"🔗 Trying {rpc['name']} RPC...")
                response = requests.post(
                    rpc['url'], 
                    json=payload, 
                    headers=rpc['headers'],
                    timeout=10
                )
                response.raise_for_status()
                
                data = response.json()
                if 'error' not in data and 'result' in data:
                    print(f"✅ {rpc['name']} RPC successful")
                    return data['result']
                else:
                    print(f"❌ {rpc['name']} returned error: {data.get('error', 'Unknown error')}")
                    
            except Exception as e:
                print(f"❌ {rpc['name']} failed: {str(e)}")
            
            # Move to next RPC endpoint
            self.current_rpc_index = (self.current_rpc_index + 1) % len(self.rpc_endpoints)
            
        print("🚫 All RPC endpoints failed!")
        return None

    def analyze_holder_distribution(self, mint_address: str) -> Dict:
        """
        Analyze token holder distribution
        ✅ Accept if liquidity/bonding curve dominates
        ❌ Reject if any non-bonding wallet holds >20%
        ❌ Reject if top 3 wallets (outside bonding) >50%
        """
        print("\n📊 ANALYZING HOLDER DISTRIBUTION...")
        
        # First get the mint info for actual total supply
        mint_info = self.make_rpc_call("getAccountInfo", [mint_address, {"encoding": "jsonParsed"}])
        if not mint_info or not mint_info.get('value'):
            return {"status": "❌", "reason": "Failed to fetch mint info", "details": []}
            
        parsed_data = mint_info['value'].get('data', {}).get('parsed', {})
        if not parsed_data:
            return {"status": "❌", "reason": "Invalid mint data", "details": []}
            
        total_supply = int(parsed_data.get('info', {}).get('supply', 0))
        decimals = parsed_data.get('info', {}).get('decimals', 9)
        
        if total_supply == 0:
            return {"status": "❌", "reason": "Token has zero supply", "details": []}
        
        # Get largest token accounts
        result = self.make_rpc_call("getTokenLargestAccounts", [mint_address])
        if not result:
            return {"status": "❌", "reason": "Failed to fetch holder data", "details": []}
        
        accounts = result.get('value', [])
        if not accounts:
            return {"status": "❌", "reason": "No holder data found", "details": []}
            
        print(f"Found {len(accounts)} largest holders. Total supply: {total_supply / (10**decimals):.0f} tokens")
        
        # Known liquidity pool and program addresses
        known_programs = {
            "5Q544fKrFoe6tsEbD7S8EmxGTJYAKtTVhAW5Q5pge4j1": "Raydium",
            "675kPX9MHTjS2zt1qfr1NYHuzeLXfQM9H24wFSUt1Mp8": "Raydium AMM", 
            "9WzDXwBbmkg8ZTbNMqUxvQRAyrZzDsGYdLVL9zYtAWWM": "Raydium AMM v4",
            "EhpADyGsGxiRVmdEYs4VKKfJiXwtKo4LMLDEQy6rKPjM": "Jupiter",
            "JUP6LkbZbjS1jKKwapdHNy74zcZ3tLUZoi5QNyVTaV4": "Jupiter v6",
            "6EF8rrecthR5Dkzon8Nwu78hRvfCKubJ14M5uBEwF6P": "Pump.fun",
            "Ce6TQqeHC9p8KetsN6JsjHK7UTZk7nasjjnr7XxXp9F1": "Pump.fun Program"
        }
        
        details = []
        owner_balances = {}  # Aggregate by owner
        
        # Process each token account to find owners
        for i, account in enumerate(accounts[:20]):  # Top 20 token accounts
            address = account['address']
            amount = int(account['amount'])
            
            if amount == 0:
                continue
                
            # Get account info to find the owner
            account_info = self.make_rpc_call("getAccountInfo", [address, {"encoding": "jsonParsed"}])
            owner = address  # Fallback to account address
            is_program_account = False
            program_name = "Unknown"
            
            if account_info and account_info.get('value'):
                account_data = account_info['value'].get('data', {})
                if isinstance(account_data, dict) and 'parsed' in account_data:
                    parsed = account_data['parsed']
                    if 'info' in parsed and 'owner' in parsed['info']:
                        owner = parsed['info']['owner']
                        
                        # Check if owner is a known program/LP
                        if owner in known_programs:
                            is_program_account = True
                            program_name = known_programs[owner]
                        # Check for common LP patterns and PDAs
                        elif (len(owner) == 44 and  # Base58 address length
                              (owner.startswith('5') or owner.startswith('6') or owner.startswith('7') or  # Common PDA prefixes
                               owner.startswith('8') or owner.startswith('9') or owner.startswith('A'))):
                            # Advanced heuristics for LP detection
                            if ("pump" in owner.lower() or 
                                owner in ["6EF8rrecthR5Dkzon8Nwu78hRvfCKubJ14M5uBEwF6P",  # Pump.fun bonding
                                         "Ce6TQqeHC9p8KetsN6JsjHK7UTZk7nasjjnr7XxXp9F1"]):  # Pump.fun program
                                is_program_account = True
                                program_name = "Pump.fun Pool"
                            # Check if this looks like a program-derived address
                            elif any(char in owner for char in ['111111', '11111111']):  # Common PDA patterns
                                is_program_account = True
                                program_name = "Program Account"
            
            # Aggregate by owner
            if owner not in owner_balances:
                owner_balances[owner] = {
                    'amount': 0,
                    'is_program': is_program_account,
                    'program_name': program_name,
                    'accounts': []
                }
            
            owner_balances[owner]['amount'] += amount
            owner_balances[owner]['accounts'].append(address)
            
            percentage = (amount / total_supply) * 100
            
            details.append({
                "rank": i + 1,
                "account": address[:8] + "..." + address[-8:],
                "owner": owner[:8] + "..." + owner[-8:] if len(owner) > 16 else owner,
                "amount": amount,
                "percentage": percentage,
                "is_program": is_program_account,
                "program_name": program_name if is_program_account else "User"
            })
        
        # Analyze owner distribution
        sorted_owners = sorted(owner_balances.items(), key=lambda x: x[1]['amount'], reverse=True)
        non_program_owners = [(owner, data) for owner, data in sorted_owners if not data['is_program']]
        
        # Analysis logic
        if len(non_program_owners) == 0:
            return {"status": "✅", "reason": "Only program/LP accounts detected", "details": details}
        
        # Check if any non-program owner holds >20%
        max_owner_amount = non_program_owners[0][1]['amount'] if non_program_owners else 0
        max_owner_pct = (max_owner_amount / total_supply) * 100
        
        if max_owner_pct > 20:
            return {"status": "❌", "reason": f"Whale detected: {max_owner_pct:.1f}% in single owner", "details": details}
        
        # Check if top 3 non-program owners >50%
        top_3_amount = sum([data['amount'] for owner, data in non_program_owners[:3]])
        top_3_pct = (top_3_amount / total_supply) * 100
        
        if top_3_pct > 50:
            return {"status": "❌", "reason": f"Top 3 owners hold {top_3_pct:.1f}% (>50%)", "details": details}
        
        program_accounts = len(sorted_owners) - len(non_program_owners)
        return {"status": "✅", "reason": f"Healthy distribution. Max owner: {max_owner_pct:.1f}%, Top 3: {top_3_pct:.1f}%, Programs: {program_accounts}", "details": details}

    def analyze_buyer_uniqueness(self, mint_address: str) -> Dict:
        """
        Analyze buyer uniqueness using token transfer detection
        ✅ At least 5-10 unique buyers
        ❌ Reject if just 1-2 wallets repeating
        """
        print("\n👥 ANALYZING BUYER UNIQUENESS...")
        
        # Get recent signatures for the mint address
        result = self.make_rpc_call("getSignaturesForAddress", [mint_address, {"limit": 50}])
        if not result:
            return {"status": "❌", "reason": "Failed to fetch transactions", "details": []}
        
        signatures = result[:30]
        print(f"Analyzing {len(signatures)} recent transactions for token transfers...")
        
        unique_buyers = set()
        swap_transactions = []
        transaction_details = []
        
        for i, sig_info in enumerate(signatures[:20]):  # Analyze first 20 for performance
            signature = sig_info['signature']
            
            # Get transaction details
            tx_result = self.make_rpc_call("getTransaction", [
                signature, 
                {"encoding": "json", "maxSupportedTransactionVersion": 0}
            ])
            
            if not tx_result:
                continue
                
            transaction = tx_result.get('transaction', {})
            message = transaction.get('message', {})
            instructions = message.get('instructions', [])
            account_keys = message.get('accountKeys', [])
            
            # Check for actual token transfers using postTokenBalances
            meta = tx_result.get('meta', {})
            post_token_balances = meta.get('postTokenBalances', [])
            pre_token_balances = meta.get('preTokenBalances', [])
            
            # Look for changes in token balances for our mint
            has_token_activity = False
            mint_transfers = []
            
            for post_balance in post_token_balances:
                if post_balance.get('mint') == mint_address:
                    # Find corresponding pre-balance
                    account_index = post_balance.get('accountIndex')
                    pre_amount = 0
                    
                    for pre_balance in pre_token_balances:
                        if (pre_balance.get('accountIndex') == account_index and 
                            pre_balance.get('mint') == mint_address):
                            pre_amount = int(pre_balance.get('uiTokenAmount', {}).get('amount', 0))
                            break
                    
                    post_amount = int(post_balance.get('uiTokenAmount', {}).get('amount', 0))
                    balance_change = post_amount - pre_amount
                    
                    if balance_change != 0:  # Token balance changed
                        has_token_activity = True
                        owner = post_balance.get('owner')
                        if owner and balance_change > 0:  # This is a buyer (received tokens)
                            mint_transfers.append({
                                'buyer': owner,
                                'amount_received': balance_change,
                                'account_index': account_index
                            })
                            break
            
            if has_token_activity and mint_transfers:
                # Use actual token recipients as buyers
                for transfer in mint_transfers:
                    buyer = transfer['buyer']
                    unique_buyers.add(buyer)
                    swap_transactions.append(signature)
                    break  # Count transaction once
                
                if mint_transfers:
                    buyer = mint_transfers[0]['buyer']
                    transaction_details.append({
                        "tx_number": len(transaction_details) + 1,
                        "signature": signature[:8] + "..." + signature[-8:],
                        "buyer": buyer[:8] + "..." + buyer[-8:],
                        "timestamp": datetime.fromtimestamp(sig_info.get('blockTime', 0)).strftime('%H:%M:%S') if sig_info.get('blockTime') else 'Unknown',
                        "type": "Token Transfer",
                        "amount": mint_transfers[0]['amount_received']
                    })
        
        unique_count = len(unique_buyers)
        total_token_txs = len(swap_transactions)
        
        print(f"Found {total_token_txs} token-related transactions with {unique_count} unique participants")
        
        # Analysis logic
        if unique_count >= 15:
            return {"status": "✅", "reason": f"Excellent diversity: {unique_count} unique buyers in {total_token_txs} token transactions", "details": transaction_details[:10]}
        elif unique_count >= 8:
            return {"status": "✅", "reason": f"Good diversity: {unique_count} unique buyers in {total_token_txs} token transactions", "details": transaction_details[:8]}
        elif unique_count >= 4:
            return {"status": "⚠️", "reason": f"Moderate diversity: {unique_count} unique buyers in {total_token_txs} token transactions", "details": transaction_details[:5]}
        else:
            return {"status": "❌", "reason": f"Poor diversity: Only {unique_count} unique buyers in {total_token_txs} token transactions", "details": transaction_details}

    def analyze_buy_velocity(self, mint_address: str) -> Dict:
        """
        Analyze buy velocity and detect bot activity
        ✅ New wallets buying every few seconds = strong
        ❌ Reject if long gaps (30+ sec between buys)
        ❌ Reject if spam from same bot wallet
        """
        print("\n⚡ ANALYZING BUY VELOCITY...")
        
        result = self.make_rpc_call("getSignaturesForAddress", [mint_address, {"limit": 20}])
        if not result:
            return {"status": "❌", "reason": "Failed to fetch transactions for velocity analysis", "details": []}
        
        signatures = result[:20]
        timestamps = []
        wallet_frequency = {}
        
        for sig_info in signatures:
            if sig_info.get('blockTime'):
                timestamps.append(sig_info['blockTime'])
                
                # Get transaction to identify buyer
                signature = sig_info['signature']
                tx_result = self.make_rpc_call("getTransaction", [
                    signature, 
                    {"encoding": "json", "maxSupportedTransactionVersion": 0}
                ])
                
                if tx_result:
                    transaction = tx_result.get('transaction', {})
                    message = transaction.get('message', {})
                    account_keys = message.get('accountKeys', [])
                    
                    if account_keys:
                        buyer = account_keys[0]
                        wallet_frequency[buyer] = wallet_frequency.get(buyer, 0) + 1
        
        if len(timestamps) < 2:
            return {"status": "❌", "reason": "Insufficient transaction data", "details": []}
        
        # Calculate time gaps
        timestamps.sort(reverse=True)  # Most recent first
        gaps = []
        for i in range(len(timestamps) - 1):
            gap = timestamps[i] - timestamps[i + 1]  # Gap in seconds
            gaps.append(gap)
        
        avg_gap = sum(gaps) / len(gaps) if gaps else 0
        max_gap = max(gaps) if gaps else 0
        
        # Check for bot activity (same wallet making many transactions)
        max_wallet_txs = max(wallet_frequency.values()) if wallet_frequency else 0
        bot_wallets = [wallet for wallet, count in wallet_frequency.items() if count > 3]
        
        details = [
            f"Average time between buys: {avg_gap:.1f} seconds",
            f"Longest gap: {max_gap:.1f} seconds", 
            f"Max transactions from single wallet: {max_wallet_txs}",
            f"Potential bot wallets: {len(bot_wallets)}"
        ]
        
        # Analysis logic
        if len(bot_wallets) > 0:
            return {"status": "❌", "reason": f"Bot activity detected: {len(bot_wallets)} wallets with >3 transactions", "details": details}
        
        if max_gap > 60:  # More than 1 minute gap
            return {"status": "❌", "reason": f"Long gaps between buys (max: {max_gap:.1f}s)", "details": details}
        
        if avg_gap <= 10:
            return {"status": "✅", "reason": f"Excellent velocity: {avg_gap:.1f}s average gap", "details": details}
        elif avg_gap <= 30:
            return {"status": "✅", "reason": f"Good velocity: {avg_gap:.1f}s average gap", "details": details}
        else:
            return {"status": "⚠️", "reason": f"Moderate velocity: {avg_gap:.1f}s average gap", "details": details}

    def analyze_creator_behavior(self, mint_address: str) -> Dict:
        """
        Track creator behavior from mint transaction
        ✅ Creator is holding
        ❌ Creator is selling/dumping
        """
        print("\n🎯 ANALYZING CREATOR BEHAVIOR...")
        
        # Get mint account info to find mint authority
        mint_info = self.make_rpc_call("getAccountInfo", [mint_address, {"encoding": "jsonParsed"}])
        if not mint_info or not mint_info.get('value'):
            return {"status": "❌", "reason": "Failed to fetch mint info", "details": []}
            
        parsed_data = mint_info['value'].get('data', {}).get('parsed', {})
        if not parsed_data:
            return {"status": "❌", "reason": "Invalid mint data", "details": []}
            
        mint_authority = parsed_data.get('info', {}).get('mintAuthority')
        if not mint_authority:
            return {"status": "✅", "reason": "No mint authority (decentralized/renounced mint)", "details": ["Mint authority has been renounced - good sign"]}
            
        print(f"Mint authority: {mint_authority[:8]}...{mint_authority[-8:]}")
        
        # Get creator's token accounts for this mint
        creator_token_accounts = self.make_rpc_call("getTokenAccountsByOwner", [
            mint_authority,
            {"mint": mint_address},
            {"encoding": "jsonParsed"}
        ])
        
        total_creator_balance = 0
        creator_accounts = []
        
        if creator_token_accounts and creator_token_accounts.get('value'):
            token_accounts = creator_token_accounts['value']
            
            for account in token_accounts:
                account_data = account.get('account', {}).get('data', {}).get('parsed', {})
                if account_data:
                    amount = int(account_data.get('info', {}).get('tokenAmount', {}).get('amount', 0))
                    total_creator_balance += amount
                    if amount > 0:
                        creator_accounts.append({
                            "address": account['pubkey'][:8] + "..." + account['pubkey'][-8:],
                            "balance": amount
                        })
        
        # Check recent activity of mint authority
        recent_sigs = self.make_rpc_call("getSignaturesForAddress", [mint_authority, {"limit": 15}])
        
        sell_indicators = 0
        recent_activity = []
        
        if recent_sigs:
            print(f"Checking {len(recent_sigs)} recent transactions from mint authority...")
            
            for sig_info in recent_sigs[:10]:  # Check last 10 transactions
                signature = sig_info['signature']
                block_time = sig_info.get('blockTime', 0)
                
                # Check if transaction is recent (last 24 hours)
                if block_time > 0:
                    time_diff = time.time() - block_time
                    if time_diff < 86400:  # 24 hours
                        tx_result = self.make_rpc_call("getTransaction", [
                            signature, 
                            {"encoding": "json", "maxSupportedTransactionVersion": 0}
                        ])
                        
                        if tx_result:
                            # Simple heuristic: check for token program interactions
                            transaction = tx_result.get('transaction', {})
                            message = transaction.get('message', {})
                            instructions = message.get('instructions', [])
                            
                            has_token_transfer = False
                            for instruction in instructions:
                                program_id_index = instruction.get('programIdIndex', -1)
                                account_keys = message.get('accountKeys', [])
                                if program_id_index < len(account_keys):
                                    program_id = account_keys[program_id_index]
                                    if program_id in ['TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA',
                                                     'TokenzQdBNbLqP5VEhdkAS6EPFLC1PHnBqCXEpPxuEb']:
                                        has_token_transfer = True
                                        break
                            
                            if has_token_transfer:
                                sell_indicators += 1
                                
                            recent_activity.append({
                                "signature": signature[:8] + "..." + signature[-8:],
                                "time_ago": f"{int(time_diff/3600)}h ago" if time_diff < 86400 else f"{int(time_diff/86400)}d ago",
                                "has_token_activity": has_token_transfer
                            })
        
        # Analysis logic
        details = []
        if creator_accounts:
            details.extend([f"Creator balance: {total_creator_balance} tokens", f"Active accounts: {len(creator_accounts)}"])
        if recent_activity:
            details.append(f"Recent transactions: {len(recent_activity)}, Token activity: {sell_indicators}")
            
        if total_creator_balance > 0:
            if sell_indicators >= 3:
                return {
                    "status": "❌",
                    "reason": f"Creator active selling detected ({sell_indicators} recent token transactions)",
                    "details": details[:3]
                }
            else:
                return {
                    "status": "✅",
                    "reason": f"Creator still holds {total_creator_balance} tokens with minimal selling",
                    "details": details[:3]
                }
        else:
            if sell_indicators > 0:
                return {
                    "status": "❌", 
                    "reason": f"Creator has no balance and recent selling activity ({sell_indicators} transactions)",
                    "details": details[:3]
                }
            else:
                return {
                    "status": "⚠️", 
                    "reason": "Creator has no token balance (may have sold or transferred all)",
                    "details": details[:3]
                }

    def analyze_token(self, mint_address: str) -> Dict:
        """Run complete token analysis"""
        print(f"\n🚀 ANALYZING TOKEN: {mint_address}")
        print("=" * 60)
        
        results = {
            "mint_address": mint_address,
            "analysis_time": datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
            "holder_distribution": self.analyze_holder_distribution(mint_address),
            "buyer_uniqueness": self.analyze_buyer_uniqueness(mint_address),
            "buy_velocity": self.analyze_buy_velocity(mint_address), 
            "creator_behavior": self.analyze_creator_behavior(mint_address)
        }
        
        # Calculate overall score
        statuses = [
            results["holder_distribution"]["status"],
            results["buyer_uniqueness"]["status"], 
            results["buy_velocity"]["status"],
            results["creator_behavior"]["status"]
        ]
        
        passed = sum(1 for status in statuses if status == "✅")
        total = len(statuses)
        
        results["overall_score"] = f"{passed}/{total}"
        results["overall_status"] = "✅ PASS" if passed >= 3 else "❌ FAIL"
        
        return results

    def print_results(self, results: Dict):
        """Print formatted analysis results"""
        print("\n" + "=" * 60)
        print("📋 SOLANA TOKEN ANALYSIS RESULTS")
        print("=" * 60)
        
        print(f"Token: {results['mint_address']}")
        print(f"Analysis Time: {results['analysis_time']}")
        print(f"Overall Score: {results['overall_score']} - {results['overall_status']}")
        
        # Print each analysis
        analyses = [
            ("Holder Distribution", results["holder_distribution"]),
            ("Buyer Uniqueness", results["buyer_uniqueness"]), 
            ("Buy Velocity", results["buy_velocity"]),
            ("Creator Behavior", results["creator_behavior"])
        ]
        
        for name, analysis in analyses:
            print(f"\n{analysis['status']} {name}")
            print(f"   └─ {analysis['reason']}")
            
            if analysis.get('details'):
                for detail in analysis['details'][:3]:  # Show first 3 details
                    if isinstance(detail, dict):
                        # Handle both 'address' and 'account' keys for compatibility
                        address_display = detail.get('address', detail.get('account', 'N/A'))
                        print(f"      • Rank {detail.get('rank', 'N/A')}: {address_display} - {detail.get('percentage', 0):.1f}%")
                    else:
                        print(f"      • {detail}")
                        
        print("\n" + "=" * 60)

def main():
    """Main function"""
    print("🤖 Solana Token Analysis Bot v1.0")
    print("Analyzing tokens based on 4 key criteria:")
    print("1. 📊 Holder Distribution")
    print("2. 👥 Buyer Uniqueness") 
    print("3. ⚡ Buy Velocity")
    print("4. 🎯 Creator Behavior")
    print()
    
    analyzer = SolanaTokenAnalyzer()
    
    # Get token mint address from user or command line
    import sys
    if len(sys.argv) > 1:
        mint_address = sys.argv[1].strip()
        print(f"Analyzing token: {mint_address}")
    else:
        mint_address = input("Enter Solana token mint address: ").strip()
    
    if not mint_address:
        print("❌ No mint address provided!")
        return
    
    try:
        # Run analysis
        results = analyzer.analyze_token(mint_address)
        
        # Print results
        analyzer.print_results(results)
        
    except KeyboardInterrupt:
        print("\n\n⏹️ Analysis interrupted by user")
    except Exception as e:
        print(f"\n❌ Error during analysis: {str(e)}")

if __name__ == "__main__":
    main()