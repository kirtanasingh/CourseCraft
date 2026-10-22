import { useState } from "react";
import { Button } from "../components/ui/button";
import { Textarea } from "../components/ui/textarea";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "../components/ui/tabs";
import { Send, Sparkles, Code, HelpCircle, BarChart } from "lucide-react";

export function LiveClassScreen() {
  const [prompt, setPrompt] = useState("");
  const [activeTab, setActiveTab] = useState("mcqs");
  const [generatedContent, setGeneratedContent] = useState<any>(null);
  const [isGenerating, setIsGenerating] = useState(false);

  const handleGenerate = () => {
    setIsGenerating(true);
    
    setTimeout(() => {
      if (activeTab === "mcqs") {
        setGeneratedContent({
          type: "mcqs",
          questions: [
            {
              id: 1,
              question: "What is the time complexity of binary search algorithm?",
              options: ["O(n)", "O(log n)", "O(n²)", "O(1)"],
              correct: 1,
              co: "CO2",
              bloom: "L2"
            },
            {
              id: 2,
              question: "Which data structure uses LIFO principle?",
              options: ["Queue", "Stack", "Array", "Linked List"],
              correct: 1,
              co: "CO1",
              bloom: "L1"
            },
            {
              id: 3,
              question: "What is the worst case time complexity of Quick Sort?",
              options: ["O(n log n)", "O(n²)", "O(n)", "O(log n)"],
              correct: 1,
              co: "CO3",
              bloom: "L2"
            }
          ]
        });
      } else if (activeTab === "polls") {
        setGeneratedContent({
          type: "polls",
          poll: {
            question: "Which sorting algorithm would you use for nearly sorted data?",
            options: ["Quick Sort", "Insertion Sort", "Merge Sort", "Heap Sort"],
            context: "Consider time complexity for best-case scenarios"
          }
        });
      } else if (activeTab === "coding") {
        setGeneratedContent({
          type: "coding",
          problem: {
            title: "Reverse a Linked List",
            difficulty: "Medium",
            description: "Given the head of a singly linked list, reverse the list and return the reversed list.",
            input: "head = [1,2,3,4,5]",
            output: "[5,4,3,2,1]",
            constraints: ["The number of nodes in the list is in the range [0, 5000]"],
            co: "CO2",
            bloom: "L3"
          }
        });
      }
      setIsGenerating(false);
    }, 1500);
  };

  return (
    <div className="h-full overflow-auto" style={{ background: 'linear-gradient(135deg, #F5F3FF 0%, #FDF2F8 100%)' }}>
      <div className="p-8">
        <div className="max-w-6xl mx-auto">
          <div className="mb-8">
            <div className="flex items-center gap-3 mb-2">
              <Sparkles className="w-8 h-8" style={{ color: '#6D28D9' }} />
              <h1 style={{ color: '#1E1B4B' }}>Live Class Mode</h1>
            </div>
            <p style={{ color: '#6B7280' }}>
              Generate instant MCQs, polls, and coding questions for your classroom
            </p>
          </div>

          <div className="grid grid-cols-3 gap-6">
            {/* Input Panel */}
            <div className="col-span-1 space-y-4">
              <div className="p-6 rounded-xl border" style={{
                background: 'rgba(255, 255, 255, 0.9)',
                backdropFilter: 'blur(10px)',
                borderColor: '#E9D5FF',
                boxShadow: '0 10px 40px rgba(109, 40, 217, 0.1)'
              }}>
                <h3 className="mb-4" style={{ color: '#111827' }}>Content Type</h3>
                <Tabs value={activeTab} onValueChange={setActiveTab}>
                  <TabsList className="grid w-full grid-cols-3 gap-2">
                    <TabsTrigger value="mcqs" className="text-xs">
                      <HelpCircle className="w-3 h-3 mr-1" />
                      MCQs
                    </TabsTrigger>
                    <TabsTrigger value="polls" className="text-xs">
                      <BarChart className="w-3 h-3 mr-1" />
                      Polls
                    </TabsTrigger>
                    <TabsTrigger value="coding" className="text-xs">
                      <Code className="w-3 h-3 mr-1" />
                      Coding
                    </TabsTrigger>
                  </TabsList>
                </Tabs>
              </div>

              <div className="p-6 rounded-xl border" style={{
                background: 'rgba(255, 255, 255, 0.9)',
                backdropFilter: 'blur(10px)',
                borderColor: '#E9D5FF',
                boxShadow: '0 10px 40px rgba(109, 40, 217, 0.1)'
              }}>
                <h3 className="mb-4" style={{ color: '#111827' }}>Input Prompt</h3>
                <Textarea
                  placeholder="E.g., Generate 3 MCQs on binary search trees covering CO2 and L3 Bloom level..."
                  value={prompt}
                  onChange={(e) => setPrompt(e.target.value)}
                  className="min-h-32 mb-4"
                />
                <Button
                  className="w-full"
                  style={{ background: 'linear-gradient(135deg, #6D28D9 0%, #EC4899 100%)', color: '#FFFFFF', border: 'none' }}
                  onClick={handleGenerate}
                  disabled={isGenerating}
                >
                  {isGenerating ? (
                    <>Generating...</>
                  ) : (
                    <>
                      <Send className="w-4 h-4 mr-2" />
                      Generate
                    </>
                  )}
                </Button>
              </div>

              <div className="p-4 rounded-xl" style={{ background: 'rgba(109, 40, 217, 0.1)' }}>
                <h4 className="text-sm mb-2" style={{ color: '#6D28D9' }}>Quick Tips</h4>
                <ul className="text-xs space-y-1" style={{ color: '#6B7280' }}>
                  <li>• Specify CO and Bloom level</li>
                  <li>• Mention topic/concept</li>
                  <li>• Set difficulty level</li>
                  <li>• Define question count</li>
                </ul>
              </div>
            </div>

            {/* Output Panel */}
            <div className="col-span-2">
              <div className="p-6 rounded-xl border" style={{
                background: 'rgba(255, 255, 255, 0.9)',
                backdropFilter: 'blur(10px)',
                borderColor: '#E9D5FF',
                boxShadow: '0 10px 40px rgba(109, 40, 217, 0.1)'
              }}>
                <div className="flex items-center justify-between mb-6">
                  <h3 style={{ color: '#111827' }}>Generated Content</h3>
                  {generatedContent && (
                    <Button variant="outline" size="sm">
                      Export
                    </Button>
                  )}
                </div>

                {!generatedContent && (
                  <div className="text-center py-16">
                    <Sparkles className="w-12 h-12 mx-auto mb-4" style={{ color: '#E5E7EB' }} />
                    <p style={{ color: '#6B7280' }}>
                      Enter a prompt and click Generate to create content
                    </p>
                  </div>
                )}

                {generatedContent?.type === "mcqs" && (
                  <div className="space-y-6">
                    {generatedContent.questions.map((q: any) => (
                      <div key={q.id} className="p-5 rounded-lg border" style={{ borderColor: '#E5E7EB' }}>
                        <div className="flex items-start justify-between mb-3">
                          <h4 style={{ color: '#111827' }}>Question {q.id}</h4>
                          <div className="flex gap-2">
                            <span className="px-2 py-1 rounded text-xs" style={{
                              background: 'rgba(109, 40, 217, 0.1)',
                              color: '#6D28D9'
                            }}>
                              {q.co}
                            </span>
                            <span className="px-2 py-1 rounded text-xs" style={{ 
                              background: '#FFFBEB',
                              color: '#92400E'
                            }}>
                              {q.bloom}
                            </span>
                          </div>
                        </div>
                        
                        <p className="mb-4" style={{ color: '#111827' }}>{q.question}</p>
                        
                        <div className="space-y-2">
                          {q.options.map((option: string, idx: number) => (
                            <div
                              key={idx}
                              className="p-3 rounded-lg border"
                              style={{
                                borderColor: idx === q.correct ? '#22C55E' : '#E9D5FF',
                                background: idx === q.correct ? '#ECFDF5' : 'rgba(255, 255, 255, 0.7)'
                              }}
                            >
                              <span className="text-sm" style={{ color: '#111827' }}>
                                {String.fromCharCode(65 + idx)}. {option}
                              </span>
                            </div>
                          ))}
                        </div>
                      </div>
                    ))}
                  </div>
                )}

                {generatedContent?.type === "polls" && (
                  <div className="p-5 rounded-lg border" style={{ borderColor: '#E5E7EB' }}>
                    <h4 className="mb-3" style={{ color: '#111827' }}>Quick Poll</h4>
                    <p className="mb-4" style={{ color: '#111827' }}>
                      {generatedContent.poll.question}
                    </p>
                    <p className="text-sm mb-4 p-3 rounded" style={{ 
                      color: '#6B7280',
                      background: '#F8FAFC'
                    }}>
                      Context: {generatedContent.poll.context}
                    </p>
                    <div className="space-y-2">
                      {generatedContent.poll.options.map((option: string, idx: number) => (
                        <div 
                          key={idx}
                          className="p-3 rounded-lg border cursor-pointer hover:bg-gray-50 transition-colors"
                          style={{ borderColor: '#E5E7EB' }}
                        >
                          <span className="text-sm" style={{ color: '#111827' }}>
                            {String.fromCharCode(65 + idx)}. {option}
                          </span>
                        </div>
                      ))}
                    </div>
                  </div>
                )}

                {generatedContent?.type === "coding" && (
                  <div className="space-y-4">
                    <div className="p-5 rounded-lg border" style={{ borderColor: '#E5E7EB' }}>
                      <div className="flex items-start justify-between mb-4">
                        <div>
                          <h4 className="mb-1" style={{ color: '#111827' }}>
                            {generatedContent.problem.title}
                          </h4>
                          <span className="px-2 py-1 rounded text-xs" style={{ 
                            background: '#FFFBEB',
                            color: '#92400E'
                          }}>
                            {generatedContent.problem.difficulty}
                          </span>
                        </div>
                        <div className="flex gap-2">
                          <span className="px-2 py-1 rounded text-xs" style={{ 
                            background: '#EEF2FF',
                            color: '#4F46E5'
                          }}>
                            {generatedContent.problem.co}
                          </span>
                          <span className="px-2 py-1 rounded text-xs" style={{ 
                            background: '#FFFBEB',
                            color: '#92400E'
                          }}>
                            {generatedContent.problem.bloom}
                          </span>
                        </div>
                      </div>

                      <p className="mb-4" style={{ color: '#6B7280' }}>
                        {generatedContent.problem.description}
                      </p>

                      <div className="space-y-3">
                        <div className="p-3 rounded" style={{ background: '#F8FAFC' }}>
                          <p className="text-xs mb-1" style={{ color: '#6B7280' }}>Example Input:</p>
                          <code className="text-sm" style={{ color: '#111827' }}>
                            {generatedContent.problem.input}
                          </code>
                        </div>

                        <div className="p-3 rounded" style={{ background: '#F8FAFC' }}>
                          <p className="text-xs mb-1" style={{ color: '#6B7280' }}>Expected Output:</p>
                          <code className="text-sm" style={{ color: '#111827' }}>
                            {generatedContent.problem.output}
                          </code>
                        </div>

                        <div className="p-3 rounded" style={{ background: '#F8FAFC' }}>
                          <p className="text-xs mb-2" style={{ color: '#6B7280' }}>Constraints:</p>
                          {generatedContent.problem.constraints.map((c: string, idx: number) => (
                            <p key={idx} className="text-xs" style={{ color: '#111827' }}>
                              • {c}
                            </p>
                          ))}
                        </div>
                      </div>
                    </div>
                  </div>
                )}
              </div>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}