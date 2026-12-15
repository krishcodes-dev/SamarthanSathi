import { useEffect, useState } from 'react';
import {
    MessageSquare,
    BrainCircuit,
    MapPin,
    Ambulance,
    CheckCircle,
    ScanLine,
    Database,
} from 'lucide-react';

export default function PipelineVisualizer() {
    const [activeStep, setActiveStep] = useState(0);

    // Loop through the 4 steps
    useEffect(() => {
        // A decoration: people who asked for less motion get the still picture.
        if (window.matchMedia?.('(prefers-reduced-motion: reduce)').matches) return;
        const interval = setInterval(() => {
            setActiveStep((prev) => (prev + 1) % 5); // 5 steps including reset pause
        }, 2000);
        return () => clearInterval(interval);
    }, []);

    const steps = [
        {
            id: 1,
            title: 'Incoming Request',
            icon: MessageSquare,
            description: 'A free-text SOS message',
            color: 'blue',
            visual: (isActive: boolean) => (
                <div
                    className={`relative flex items-center justify-center w-16 h-16 rounded-2xl bg-surface border-2 transition-all duration-500 ${isActive ? 'border-brand shadow-xl scale-110' : 'border-line grayscale opacity-50'}`}
                >
                    <MessageSquare size={32} className={isActive ? 'text-brand' : 'text-muted'} />
                    {isActive && (
                        <div className="absolute -top-2 -right-2 bg-danger text-canvas text-[10px] font-bold px-1.5 py-0.5 rounded-full animate-bounce">
                            SOS
                        </div>
                    )}
                </div>
            ),
        },
        {
            id: 2,
            title: 'Analysis',
            icon: BrainCircuit,
            description: 'Rules and spaCy extract the need; rules score urgency U1–U5',
            color: 'purple',
            visual: (isActive: boolean) => (
                <div
                    className={`relative flex items-center justify-center w-16 h-16 rounded-2xl bg-surface border-2 transition-all duration-500 ${isActive ? 'border-brand shadow-xl scale-110' : 'border-line grayscale opacity-50'}`}
                >
                    <BrainCircuit size={32} className={isActive ? 'text-brand' : 'text-muted'} />
                    {isActive && (
                        <>
                            <ScanLine
                                size={48}
                                className="absolute text-brand animate-ping opacity-20"
                            />
                            <div className="absolute top-0 w-full h-1 bg-brand/10 animate-scan"></div>
                        </>
                    )}
                </div>
            ),
        },
        {
            id: 3,
            title: 'Geospatial Match',
            icon: MapPin,
            description: 'Nearby resources ranked by distance and stock',
            color: 'orange',
            visual: (isActive: boolean) => (
                <div
                    className={`relative flex items-center justify-center w-16 h-16 rounded-2xl bg-surface border-2 transition-all duration-500 ${isActive ? 'border-brand shadow-xl scale-110' : 'border-line grayscale opacity-50'}`}
                >
                    <Database size={32} className={isActive ? 'text-brand' : 'text-muted'} />
                    {isActive && (
                        <div className="absolute inset-0 border-2 border-brand rounded-full animate-[ping_1.5s_ease-in-out_infinite]"></div>
                    )}
                </div>
            ),
        },
        {
            id: 4,
            title: 'Dispatch',
            icon: Ambulance,
            description: 'Stock reserved for the request',
            color: 'green',
            visual: (isActive: boolean) => (
                <div
                    className={`relative flex items-center justify-center w-16 h-16 rounded-2xl bg-surface border-2 transition-all duration-500 ${isActive ? 'border-brand shadow-xl scale-110' : 'border-line grayscale opacity-50'}`}
                >
                    <CheckCircle size={32} className={isActive ? 'text-brand' : 'text-muted'} />
                    {isActive && (
                        <div className="absolute -bottom-2 px-2 py-0.5 bg-success/15 text-success text-[10px] font-bold rounded-full">
                            SENT
                        </div>
                    )}
                </div>
            ),
        },
    ];

    return (
        <div className="py-12 bg-surface rounded-3xl border border-line overflow-hidden relative">
            {/* Background Grid Accent */}
            <div className="absolute inset-0 grid grid-cols-[repeat(20,minmax(0,1fr))] opacity-[0.02] pointer-events-none">
                {[...Array(400)].map((_, i) => (
                    <div key={i} className="border border-fg/10"></div>
                ))}
            </div>

            <div className="max-w-5xl mx-auto px-6 relative z-10">
                {/* Desktop Horizontal Layout */}
                <div className="hidden md:flex items-center justify-between relative">
                    {/* Connecting Line */}
                    <div className="absolute top-8 left-0 w-full h-1 bg-line -z-10 rounded-full overflow-hidden">
                        <div
                            className="h-full bg-gradient-to-r from-ring to-brand transition-all duration-500 ease-linear"
                            style={{
                                width: `${Math.min((activeStep / 3) * 100, 100)}%`,
                                opacity: activeStep === 4 ? 0 : 1,
                            }}
                        />
                    </div>

                    {steps.map((step, idx) => {
                        const isActive = idx === activeStep; // current step active
                        const isPast = idx < activeStep; // past steps remain highlighted? Optional visual choice.

                        return (
                            <div
                                key={step.id}
                                className="flex flex-col items-center text-center w-64 group"
                            >
                                {step.visual(isActive || (isPast && activeStep !== 4))}

                                <div className="mt-6">
                                    <h4
                                        className={`text-lg font-semibold ${isActive ? 'text-fg' : 'text-fg'}`}
                                    >
                                        {step.title}
                                    </h4>
                                    <p className="text-sm text-muted mt-1 max-w-[180px]">
                                        {step.description}
                                    </p>
                                </div>
                            </div>
                        );
                    })}
                </div>

                {/* Mobile Vertical Layout */}
                <div className="md:hidden space-y-8 relative">
                    <div className="absolute left-8 top-0 bottom-0 w-0.5 bg-line -z-10">
                        <div
                            className="w-full bg-gradient-to-b from-ring to-brand transition-all duration-500"
                            style={{
                                height: `${Math.min((activeStep / 3) * 100, 100)}%`,
                                opacity: activeStep === 4 ? 0 : 1,
                            }}
                        />
                    </div>

                    {steps.map((step, idx) => (
                        <div key={step.id} className="flex items-center gap-6">
                            {step.visual(idx <= activeStep && activeStep !== 4)}
                            <div className="">
                                <h4 className="text-lg font-semibold text-fg">{step.title}</h4>
                                <p className="text-sm text-muted">{step.description}</p>
                            </div>
                        </div>
                    ))}
                </div>
            </div>
        </div>
    );
}
