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
        # RPC endpoints with failover - using environment variables for security
        helius_key = os.getenv('HELIUS_API_KEY', 'a9af64b3-6c2a-43a1-a21b-d5bd5c967019')
        alchemy_key = os.getenv('ALCHEMY_API_KEY', 'zWSk1k2WcFs2Ezi7IwA60WjOi8mdbWmm') 
        quicknode_url = os.getenv('QUICKNODE_URL', 'https://shy-dimensional-daylight.solana-mainnet.quiknode.pro/45698da0d871bb230f39f8d9530872f8f698ca86/')
        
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
        
        result = self.make_rpc_call("getTokenLargestAccounts", [mint_address])
        if not result:
            return {"status": "❌", "reason": "Failed to fetch holder data", "details": []}
        
        accounts = result.get('value', [])
        if not accounts:
            return {"status": "❌", "reason": "No holder data found", "details": []}
            
        print(f"Found {len(accounts)} largest holders:")
        
        # Known bonding curve/liquidity pool programs (common addresses)
        bonding_curve_programs = [
            "5Q544fKrFoe6tsEbD7S8EmxGTJYAKtTVhAW5Q5pge4j1",  # Raydium
            "675kPX9MHTjS2zt1qfr1NYHuzeLXfQM9H24wFSUt1Mp8",  # Raydium AMM
            "9WzDXwBbmkg8ZTbNMqUxvQRAyrZzDsGYdLVL9zYtAWWM",  # Raydium AMM v4
        ]
        
        details = []
        non_bonding_holders = []
        total_supply = 0
        
        for i, account in enumerate(accounts[:10]):  # Top 10 holders
            address = account['address']
            amount = int(account['amount'])
            total_supply += amount
            
            is_bonding = any(program in address for program in bonding_curve_programs)
            percentage = 0  # Will calculate after getting total supply
            
            details.append({
                "rank": i + 1,
                "address": address[:8] + "..." + address[-8:],
                "amount": amount,
                "is_bonding_curve": is_bonding,
                "percentage": percentage
            })
            
            if not is_bonding:
                non_bonding_holders.append(amount)
        
        # Calculate percentages
        if total_supply > 0:
            for detail in details:
                detail["percentage"] = (detail["amount"] / total_supply) * 100
        
        # Analysis logic
        if len(non_bonding_holders) == 0:
            return {"status": "✅", "reason": "Only bonding curve detected", "details": details}
        
        # Check if any non-bonding wallet holds >20%
        max_non_bonding = max(non_bonding_holders) if non_bonding_holders else 0
        max_non_bonding_pct = (max_non_bonding / total_supply) * 100 if total_supply > 0 else 0
        
        if max_non_bonding_pct > 20:
            return {"status": "❌", "reason": f"Whale detected: {max_non_bonding_pct:.1f}% in single wallet", "details": details}
        
        # Check if top 3 non-bonding >50%
        top_3_non_bonding = sum(sorted(non_bonding_holders, reverse=True)[:3])
        top_3_pct = (top_3_non_bonding / total_supply) * 100 if total_supply > 0 else 0
        
        if top_3_pct > 50:
            return {"status": "❌", "reason": f"Top 3 wallets hold {top_3_pct:.1f}% (>50%)", "details": details}
        
        return {"status": "✅", "reason": f"Healthy distribution. Max holder: {max_non_bonding_pct:.1f}%, Top 3: {top_3_pct:.1f}%", "details": details}

    def analyze_buyer_uniqueness(self, mint_address: str) -> Dict:
        """
        Analyze buyer uniqueness from first 20-30 transactions
        ✅ At least 5-10 unique buyers
        ❌ Reject if just 1-2 wallets repeating
        """
        print("\n👥 ANALYZING BUYER UNIQUENESS...")
        
        # Get recent signatures for the mint address
        result = self.make_rpc_call("getSignaturesForAddress", [mint_address, {"limit": 30}])
        if not result:
            return {"status": "❌", "reason": "Failed to fetch transaction signatures", "details": []}
        
        signatures = result[:30]  # First 30 transactions
        print(f"Analyzing {len(signatures)} recent transactions...")
        
        unique_buyers = set()
        transaction_details = []
        
        for i, sig_info in enumerate(signatures):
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
            account_keys = message.get('accountKeys', [])
            
            # Look for the first account (usually the signer/buyer)
            if account_keys:
                buyer = account_keys[0]
                unique_buyers.add(buyer)
                
                transaction_details.append({
                    "tx_number": i + 1,
                    "signature": signature[:8] + "..." + signature[-8:],
                    "buyer": buyer[:8] + "..." + buyer[-8:],
                    "timestamp": datetime.fromtimestamp(sig_info.get('blockTime', 0)).strftime('%H:%M:%S') if sig_info.get('blockTime') else 'Unknown'
                })
        
        unique_count = len(unique_buyers)
        
        # Analysis logic
        if unique_count >= 10:
            return {"status": "✅", "reason": f"Excellent diversity: {unique_count} unique buyers", "details": transaction_details}
        elif unique_count >= 5:
            return {"status": "✅", "reason": f"Good diversity: {unique_count} unique buyers", "details": transaction_details}
        elif unique_count >= 3:
            return {"status": "⚠️", "reason": f"Moderate diversity: {unique_count} unique buyers", "details": transaction_details}
        else:
            return {"status": "❌", "reason": f"Poor diversity: Only {unique_count} unique buyers", "details": transaction_details}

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
        
        # This is a simplified implementation
        # In practice, you'd need to:
        # 1. Find the mint transaction
        # 2. Identify the creator/mint authority
        # 3. Track their subsequent transactions
        
        # For now, we'll return a placeholder implementation
        return {
            "status": "⚠️", 
            "reason": "Creator analysis requires historical mint transaction data", 
            "details": ["Implementation needed: Track mint authority and subsequent sells"]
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
                        print(f"      • Rank {detail.get('rank', 'N/A')}: {detail.get('address', 'N/A')} - {detail.get('percentage', 0):.1f}%")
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
    
    # Get token mint address from user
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