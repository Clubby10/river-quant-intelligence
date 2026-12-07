/** Manage the dashboard WebSocket connection and live market state. */

import { useEffect, useState } from "react";
import { isMarketPriceMessage } from "../types/market";
import type { ConnectionStatus, MarketPrice } from "../types/market";

export function useMarketStream() {
    const [price, setPrice] = useState<MarketPrice | null>(null);

    const [connectionStatus, setConnectionStatus] = useState<ConnectionStatus>("connecting");

    useEffect(() => {
        const protocol = window.location.protocol === "https:" ? "wss:" : "ws:";
        const socket = new WebSocket(`${protocol}//${window.location.host}/ws/market`);
        
        let active = true;

        socket.onopen = () => {
            if (!active) {
                return;
            }

            setConnectionStatus("connected")
            console.log("Market WebSocket connected");
        };

        socket.onmessage = (event: MessageEvent<string>) => {
            if (!active) {
                return;
            }

            try {
                const message: unknown = JSON.parse(event.data);
                if (isMarketPriceMessage(message)) {
                    setPrice(message.data);
                    return;
                }

                if (typeof message === "object" && message !== null && "type" in message && message.type === "error" && "source" in message && message.source === "market_price") {
                    setPrice(null);
                }
            } catch (error) {
                console.error("Failed to process market message", error);
            }
        };

        socket.onerror = () => {
            if (!active) {
                return;
            }

            setConnectionStatus("error");
            setPrice(null);
            console.error("Market WebSocket error");
        };

        socket.onclose = () => {
            if(!active) {
                return;
            }

            setConnectionStatus("disconnected");
            setPrice(null);
            console.log("Market WebSocket disconnected");
        };

        return () => {
            active = false;
            socket.close();
        };
    }, []);

    return { price, connectionStatus };
}